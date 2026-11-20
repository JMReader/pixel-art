#!/usr/bin/env python3
"""gen_native.py — genera imágenes en ChatGPT/Gemini manejando TU Chrome real.

Playwright solo lanza el navegador con el perfil persistente (sesión ya
logueada). TODA la interacción con la página va por page.evaluate() = llamadas
DOM directas: no hay clicks ni locators → no existe "element detached",
"disabled" ni "not stable".

  - prompt: paste sintético (un solo mensaje, \\n incluidos)
  - adjunto: 4 vías hasta confirmar chip de subida — paste sintético, drop,
    input[type=file] oculto, portapapeles real + Cmd+V. Si ninguna pega,
    aborta ANTES de enviar (no genera sin referencia) + screenshot debug.
  - enviar: Enter real (trusted) sobre el composer enfocado
  - imagen: Set baseline de srcs + fetch(src)→base64 (sin botón Download)
  - anti-falso-positivo: md5 contra raws viejos; si es idéntico, sigue esperando
  - --same-chat: guarda la URL del chat en ~/.pixel-art/chats.json y la
    retoma en corridas futuras → iterá "keep this, fix that" en el MISMO
    chat (consistencia mucho mayor que describir de nuevo).

Uso:
  gen_native.py --provider chatgpt --prompt "..." --out raw.png
  gen_native.py --provider chatgpt --prompt-file p.txt --image ref.png --out raw.png
  gen_native.py --provider chatgpt --prompt-file p2.txt --image ref.png \
      --same-chat --out raw2.png
"""
import argparse, base64, hashlib, json, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright

PROFILE = Path.home() / ".pixel-art" / "browser-profile"
CONFIG = Path.home() / ".pixel-art" / "config.json"
CHATS = Path.home() / ".pixel-art" / "chats.json"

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
ATTACH_JS = """(payload) => {
  const el = %s;
  if (!el) return 'no-composer';
  const bytes = Uint8Array.from(atob(payload.b64), c => c.charCodeAt(0));
  const file = new File([bytes], payload.name || 'reference.png',
                        {type: payload.type || 'image/png'});
  const dt = new DataTransfer();
  dt.items.add(file);
  el.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
  return 'ok';
}""" % COMPOSER_JS

# vía 2: drop sintético sobre el composer (los dropzones suelen aceptarlo
# aunque el paste sintético sea ignorado)
DROP_JS = """(payload) => {
  const el = %s || document.body;
  const bytes = Uint8Array.from(atob(payload.b64), c => c.charCodeAt(0));
  const file = new File([bytes], payload.name, {type: payload.type});
  const dt = new DataTransfer();
  dt.items.add(file);
  for (const t of ['dragover', 'drop'])
    el.dispatchEvent(new DragEvent(t, {dataTransfer: dt, bubbles: true, cancelable: true}));
  return 'ok';
}""" % COMPOSER_JS

# vía 4: escribir la imagen al portapapeles real (ClipboardItem) → Cmd+V
CLIP_WRITE_JS = """async (payload) => {
  const bytes = Uint8Array.from(atob(payload.b64), c => c.charCodeAt(0));
  const blob = new Blob([bytes], {type: payload.type});
  await navigator.clipboard.write([new ClipboardItem({[payload.type]: blob})]);
  return 'ok';
}"""

# ¿hay un adjunto subido/subiéndose en el composer?
HAS_ATTACH_JS = """() => {
  const sel = ['[data-testid*="attachment"]', '[class*="attachment"]',
               '[class*="upload"]', 'form img', '#prompt-textarea ~ div img',
               '[data-testid*="composer"] img'].join(',');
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
  window.__before = new Set([...document.images].map(i => i.src).filter(Boolean));
  window.__assistantCountBefore = document.querySelectorAll(
    '[data-message-author-role="assistant"], model-response, .model-response-text'
  ).length;
  const el = %s;
  if (el) el.focus();
  const btn = [...document.querySelectorAll('button')].find(b =>
    /send|enviar/i.test(b.getAttribute('aria-label') || '')
    || (b.dataset.testid || '') === 'send-button');
  if (btn && !btn.disabled) { btn.click(); return 'clicked'; }
  return 'no-btn';
}""" % COMPOSER_JS

# estado de la generación: ¿sigue generando? ¿hay imgs nuevas grandes del assistant?
POLL_JS = """(grabMode) => {
  const stop = [...document.querySelectorAll('button')].some(b => {
    if (!b.offsetParent) return false;
    if ((b.dataset.testid || '') === 'stop-button') return true;
    const lbl = (b.getAttribute('aria-label') || b.innerText || '').trim();
    return /^(stop( generating| streaming)?|detener( generaci[oó]n)?)$/i.test(lbl);
  });
  const before = window.__before || new Set();
  // buscar primero dentro de mensajes del assistant (nunca confundir con la ref subida)
  const assistantBoxes = [...document.querySelectorAll(
    '[data-message-author-role="assistant"], model-response, .model-response-text'
  )];
  let pool = [];
  if (assistantBoxes.length) {
    const boxes = grabMode ? assistantBoxes : assistantBoxes.slice(window.__assistantCountBefore || 0);
    for (const box of boxes) pool.push(...box.querySelectorAll('img'));
  } else {
    pool = [...document.images].filter(
      i => !i.closest('[data-message-author-role="user"], form')
    );
  }
  const imgs = pool
    .filter(i => i.complete && i.naturalWidth >= 256 && i.naturalHeight >= 256
              && i.src && !/avatar|profile|favicon|icon/i.test(i.src)
              && (grabMode || !before.has(i.src)))
    .map(i => i.src);
  return {generating: stop, candidates: imgs, url: location.href};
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


def confirm_attach(page, secs):
    for _ in range(secs):
        time.sleep(1)
        try:
            if page.evaluate(HAS_ATTACH_JS):
                return True
        except Exception:
            pass
    return False


def attach_image(page, img):
    """4 vías para que la referencia llegue de verdad. Devuelve True si el
    chip/thumb de adjunto apareció en el composer."""
    b64 = base64.b64encode(Path(img).read_bytes()).decode()
    mime = ("image/jpeg" if str(img).lower().endswith((".jpg", ".jpeg"))
            else "image/png")
    payload = {"b64": b64, "name": Path(img).name, "type": mime}
    try:
        page.evaluate(ATTACH_JS, payload)
        if confirm_attach(page, 10):
            return "paste"
    except Exception:
        pass
    try:
        page.evaluate(DROP_JS, payload)
        if confirm_attach(page, 10):
            return "drop"
    except Exception:
        pass
    try:
        inp = page.query_selector("input[type='file']")
        if inp:
            inp.set_input_files(str(img))
            if confirm_attach(page, 10):
                return "file-input"
    except Exception:
        pass
    try:
        page.evaluate(CLIP_WRITE_JS, payload)
        page.evaluate("() => { const el = %s; el && el.focus(); }" % COMPOSER_JS)
        page.keyboard.press("Meta+V")
        if confirm_attach(page, 12):
            return "clipboard+paste"
    except Exception:
        pass
    return None


def save_chat(provider, url):
    if not url or url == PROVIDERS[provider]["url"]:
        return
    try:
        data = json.loads(CHATS.read_text()) if CHATS.exists() else {}
    except Exception:
        data = {}
    data[provider] = url
    try:
        CHATS.write_text(json.dumps(data, indent=2))
    except Exception:
        pass


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--provider", choices=list(PROVIDERS), default="chatgpt")
    a.add_argument("--prompt"); a.add_argument("--prompt-file")
    a.add_argument("--image", action="append", default=[])
    a.add_argument("--out", required=True)
    a.add_argument("--timeout", type=int, default=420)
    a.add_argument("--same-chat", action="store_true",
                   help="retoma el último chat del provider y guarda el actual")
    a.add_argument("--grab", action="store_true",
                   help="no envía prompt; solo agarra la última imagen grande del chat")
    a = a.parse_args()

    prompt = Path(a.prompt_file).read_text() if a.prompt_file else (a.prompt or "")
    if not a.grab and not prompt.strip():
        sys.exit("falta --prompt o --prompt-file")

    # hashes de imágenes previas + referencias adjuntas para nunca bajarlas por error
    known = set()
    for ref_img in a.image:
        try: known.add(sh(ref_img))
        except Exception: pass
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
        try:
            ctx.grant_permissions(["clipboard-read", "clipboard-write"],
                                  origin="https://chatgpt.com")
        except Exception:
            pass

        url = PROVIDERS[a.provider]["url"]
        if a.same_chat or a.grab:
            try:
                saved = json.loads(CHATS.read_text()).get(a.provider)
                if saved:
                    url = saved
                    print(f"[{a.provider}] retomando chat previo: {url}")
            except Exception:
                pass

        print(f"[{a.provider}] abriendo {url}")
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=90000)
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

            # 2) adjuntos: 4 vías hasta confirmar; si ninguna pega se aborta
            #    ANTES de enviar (generar sin la ref es generación perdida)
            for img in a.image:
                via = attach_image(page, img)
                if via:
                    print(f"adjuntado {img} (vía {via})")
                else:
                    try:
                        page.screenshot(path="/tmp/gen_native_attach_fail.png")
                        print("debug: screenshot en /tmp/gen_native_attach_fail.png")
                    except Exception:
                        pass
                    sys.exit(f"ERROR: no se pudo adjuntar {img} por ninguna vía; "
                             "no se envió el prompt (la ref es obligatoria)")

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
                st = page.evaluate(POLL_JS, bool(a.grab))
            except Exception:
                time.sleep(2.5); continue
            # apenas ChatGPT/Gemini asigna URL de conversación (/c/... o /app/...), guardarla
            cur_url = st.get("url") or page.url
            if cur_url and cur_url != PROVIDERS[a.provider]["url"]:
                save_chat(a.provider, cur_url)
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
            if not a.grab and stable[key] < 2:  # ~5s estable
                time.sleep(2.5); continue
            # candidata estable: extraer la última (más reciente del chat)
            src = cands[-1]
            png = None
            if src.startswith(("http://", "https://")):
                try:
                    resp = ctx.request.get(src, timeout=30000)
                    if resp.ok:
                        png = resp.body()
                except Exception:
                    png = None
            if not png:
                try:
                    b64 = page.evaluate(FETCH_B64_JS, src)
                    png = base64.b64decode(b64)
                except Exception as e:
                    print(f"aviso: descarga falló ({e}); reintento")
                    time.sleep(3); continue
            h = hashlib.md5(png).hexdigest()
            if h in known:
                print("era una imagen vieja remontada; la excluyo y sigo")
                try: page.evaluate("(s) => window.__before.add(s)", src)
                except Exception: pass
                last = None; continue
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            Path(a.out).write_bytes(png)
            print(f"imagen guardada en {a.out} ({len(png)//1024} KB)")
            save_chat(a.provider, page.url)
            ctx.close()
            return
        ctx.close()
        sys.exit("timeout esperando la imagen")


if __name__ == "__main__":
    main()
