#!/usr/bin/env python3
"""gen_native.py — genera imágenes en ChatGPT/Gemini manejando TU Chrome real.

Playwright solo lanza el navegador con el perfil persistente (sesión ya
logueada). TODA la interacción con la página va por page.evaluate() = llamadas
DOM directas: no hay clicks ni locators → no existe "element detached",
"disabled" ni "not stable".

  - prompt: paste sintético (un solo mensaje, \\n incluidos)
  - adjunto: File→DataTransfer→ClipboardEvent('paste') (sin tocar el botón "+")
  - enviar: Enter real (trusted) sobre el composer enfocado
  - imagen: Set baseline de srcs + fetch(src)→base64 (sin botón Download)
  - anti-falso-positivo: md5 contra raws viejos; si es idéntico, sigue esperando

Uso:
  gen_native.py --provider chatgpt --prompt "..." --out raw.png
  gen_native.py --provider chatgpt --prompt-file p.txt --image ref.png --out raw.png
"""
import argparse, base64, hashlib, json, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright

PROFILE = Path.home() / ".pixel-art" / "browser-profile"
CONFIG = Path.home() / ".pixel-art" / "config.json"

PROVIDERS = {
    "chatgpt": {"url": "https://chatgpt.com/"},
    "gemini": {"url": "https://gemini.google.com/app"},
}

COMPOSER_JS = """document.querySelector('#prompt-textarea')
  || [...document.querySelectorAll('[contenteditable="true"]')].pop()
  || document.querySelector('textarea')"""

# escribe el prompt como UN solo mensaje (paste sintético en contenteditable;
# setter nativo si es textarea) — devuelve 'ok'/'no-composer'/'short'
SET_PROMPT_JS = """(text) => {
  const el = %s;
  if (!el) return 'no-composer';
  el.focus();
  if (el.tagName === 'TEXTAREA') {
    const s = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
    s.call(el, text);
    el.dispatchEvent(new Event('input', {bubbles: true}));
  } else {
    const dt = new DataTransfer();
    dt.setData('text/plain', text);
    el.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
    // fallback: si el paste no lo agarró ProseMirror, execCommand
    if ((el.innerText || '').length < text.length * 0.9) {
      el.innerText = text;
      el.dispatchEvent(new InputEvent('input', {bubbles: true, inputType: 'insertText', data: text}));
    }
  }
  const got = (el.innerText || el.value || '').length;
  return got >= text.length * 0.9 ? 'ok' : 'short:' + got;
}""" % COMPOSER_JS

# adjunta una imagen como File pegada al composer (sin el botón "+")
ATTACH_JS = """(b64) => {
  const el = %s;
  if (!el) return 'no-composer';
  const bytes = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
  const file = new File([bytes], 'reference.png', {type: 'image/png'});
  const dt = new DataTransfer();
  dt.items.add(file);
  el.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
  return 'ok';
}""" % COMPOSER_JS

# ¿hay un adjunto subido/subiéndose en el composer?
HAS_ATTACH_JS = """() => {
  const sel = ['[data-testid*="attachment"]', '[class*="attachment"]',
               'form img', '#prompt-textarea ~ div img'].join(',');
  if (document.querySelector(sel)) return true;
  return [...document.images].some(i => (i.src || '').startsWith('blob:'));
}"""

LOGIN_JS = """() => {
  const t = [...document.querySelectorAll('a,button')]
    .map(b => (b.innerText || b.getAttribute('aria-label') || '').trim());
  return !t.some(x => /^(log in|sign up|iniciar sesi[oó]n|registr)/i.test(x));
}"""

# snapshot de srcs actuales + click al botón send por JS
SEND_JS = """() => {
  window.__before = new Set([...document.images].map(i => i.src));
  const el = %s;
  if (el) el.focus();
  const btn = [...document.querySelectorAll('button')].find(b =>
    /send|enviar/i.test(b.getAttribute('aria-label') || '')
    || (b.dataset.testid || '') === 'send-button');
  if (btn && !btn.disabled) { btn.click(); return 'clicked'; }
  return 'no-btn';
}""" % COMPOSER_JS

# estado de la generación: ¿sigue generando? ¿hay imgs nuevas grandes?
POLL_JS = """() => {
  const stop = [...document.querySelectorAll('button')].some(b =>
    /stop|detener/i.test(b.getAttribute('aria-label') || b.innerText || ''));
  const imgs = [...document.images]
    .filter(i => i.naturalWidth >= 300 && i.src && !(window.__before || new Set()).has(i.src))
    .map(i => i.src);
  return {generating: stop, candidates: imgs};
}"""

FETCH_B64_JS = """async (src) => {
  const r = await fetch(src);
  const b = await r.blob();
  const buf = await b.arrayBuffer();
  const bytes = new Uint8Array(buf);
  let bin = '';
  for (let i = 0; i < bytes.length; i += 8192)
    bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 8192));
  return btoa(bin);
}"""


def sh(p): return hashlib.md5(Path(p).read_bytes()).hexdigest()


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--provider", choices=list(PROVIDERS), default="chatgpt")
    a.add_argument("--prompt"); a.add_argument("--prompt-file")
    a.add_argument("--image", action="append", default=[])
    a.add_argument("--out", required=True)
    a.add_argument("--timeout", type=int, default=420)
    a.add_argument("--grab", action="store_true",
                   help="no envía prompt; solo agarra la última imagen grande del chat")
    a = a.parse_args()

    prompt = Path(a.prompt_file).read_text() if a.prompt_file else (a.prompt or "")
    if not a.grab and not prompt.strip():
        sys.exit("falta --prompt o --prompt-file")

    # hashes de imágenes previas para detectar re-descargas
    known = set()
    rawdir = Path(a.out).parent
    for f in rawdir.glob("*.png"):
        if f.name != Path(a.out).name:
            try: known.add(sh(f))
            except Exception: pass

    cfg = {}
    try: cfg = json.loads(CONFIG.read_text())
    except Exception: pass
    profile = Path(cfg.get("browser_profile") or PROFILE)
    profile.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        try:
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=str(profile), channel="chrome", headless=False,
                viewport=None, args=["--start-maximized",
                                     "--disable-blink-features=AutomationControlled"])
        except Exception as e:
            sys.exit(f"no se pudo abrir Chrome: {e}")
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        print(f"[{a.provider}] abriendo {PROVIDERS[a.provider]['url']}")
        try:
            page.goto(PROVIDERS[a.provider]["url"], wait_until="domcontentloaded",
                      timeout=90000)
        except Exception:
            pass
        # esperar composer presente (state=attached tolera re-mounts)
        try:
            page.wait_for_selector("#prompt-textarea, [contenteditable='true'], textarea",
                                   state="attached", timeout=60000)
            print("composer presente")
        except Exception:
            print("aviso: composer no detectado en 60s — puede estar logueándose")

        # login: esperar a que no haya botones Log in / Sign up
        t0 = time.time()
        while time.time() - t0 < 240:
            try:
                if page.evaluate(LOGIN_JS):
                    print("sesión verificada (sin botones de login)")
                    break
            except Exception:
                pass
            time.sleep(3)
        else:
            print("aviso: no pude confirmar login; sigo igual")

        send_time = time.time()
        if not a.grab:
            # 1) prompt (un solo mensaje)
            for _ in range(3):
                r = page.evaluate(SET_PROMPT_JS, prompt)
                if str(r).startswith("ok"):
                    break
                print(f"prompt: {r}, reintento")
                time.sleep(1.5)
            if not str(r).startswith("ok"):
                # fallback: tipeo real línea a línea con Shift+Enter
                try:
                    page.evaluate("() => { const el = %s; el && el.focus(); }" % COMPOSER_JS)
                    lines = prompt.split("\n")
                    for i, ln in enumerate(lines):
                        if ln: page.keyboard.type(ln, delay=1)
                        if i < len(lines) - 1: page.keyboard.press("Shift+Enter")
                    print("prompt tipeado por teclado (fallback)")
                except Exception as e:
                    print(f"aviso: no pude escribir el prompt: {e}")
            else:
                print("prompt escrito")

            # 2) adjuntos vía paste de File (sin botón "+")
            for img in a.image:
                try:
                    b64 = base64.b64encode(Path(img).read_bytes()).decode()
                    page.evaluate(ATTACH_JS, b64)
                    ok = False
                    for _ in range(8):
                        time.sleep(1)
                        if page.evaluate(HAS_ATTACH_JS):
                            ok = True; break
                    print(f"adjuntado {img}" if ok else f"aviso: adjunto sin confirmar {img}")
                except Exception as e:
                    print(f"aviso: no pude adjuntar {img}: {e}")

            # 3) enviar: click JS al botón; fallback Enter real (trusted)
            time.sleep(1)
            r = page.evaluate(SEND_JS)
            if r != "clicked":
                try:
                    page.evaluate("() => { const el = %s; el && el.focus(); }" % COMPOSER_JS)
                    page.keyboard.press("Enter")
                    r = "enter"
                except Exception as e:
                    print(f"aviso: no pude enviar: {e}")
            print(f"prompt enviado ({r}); esperando imagen...")
            send_time = time.time()

        # 4) esperar fin de generación + imagen nueva ≥300px
        deadline = time.time() + (a.timeout if not a.grab else max(a.timeout, 600))
        stable, last = {}, None
        while time.time() < deadline:
            now = time.time()
            if not a.grab and now - send_time < 10:
                time.sleep(2.5); continue
            try:
                st = page.evaluate(POLL_JS)
            except Exception:
                time.sleep(2.5); continue
            if st.get("generating"):
                stable = {}; time.sleep(2.5); continue
            cands = st.get("candidates") or []
            if not cands:
                stable = {}; time.sleep(2.5); continue
            key = "|".join(cands[-3:])
            if key == last:
                stable[key] = stable.get(key, 0) + 1
            else:
                stable = {key: 1}
            last = key
            if stable[key] < 2:  # ~5s estable
                time.sleep(2.5); continue
            # candidata estable: extraer la última (más reciente del chat)
            src = cands[-1]
            try:
                b64 = page.evaluate(FETCH_B64_JS, src)
            except Exception as e:
                print(f"aviso: fetch falló ({e}); reintento")
                time.sleep(3); continue
            png = base64.b64decode(b64)
            h = hashlib.md5(png).hexdigest()
            if h in known:
                print("era una imagen vieja remontada; la excluyo y sigo")
                try: page.evaluate("(s) => window.__before.add(s)", src)
                except Exception: pass
                last = None; continue
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            Path(a.out).write_bytes(png)
            print(f"imagen guardada en {a.out} ({len(png)//1024} KB)")
            ctx.close()
            return
        ctx.close()
        sys.exit("timeout esperando la imagen")


if __name__ == "__main__":
    main()
