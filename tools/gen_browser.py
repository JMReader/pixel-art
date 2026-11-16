#!/usr/bin/env python3
"""
gen_browser.py — "argentinian connect": genera la imagen manejando la web de
Gemini o ChatGPT con Playwright, usando el perfil del usuario (sesión logueada).

  python3 gen_browser.py --provider gemini --prompt "..." --out raw.png
  python3 gen_browser.py --provider chatgpt --prompt "..." --image ref.png --out raw.png
  python3 gen_browser.py --provider gemini --grab --out raw.png   # modo manual:
      abre el chat, el usuario genera a mano y el script agarra la primera imagen nueva.

Perfil del navegador: ~/.pixel-art/browser-profile (persistente: el login se
mantiene entre usos). Requiere: pip install playwright y, si no hay Chrome de
sistema, python3 -m playwright install chromium.

Flujo: abre la web -> ESPERA a que el usuario esté logueado (detecta botones
"Log in"/"Sign up"; si aparecen, avisa y espera hasta 10 min) -> manda el prompt
-> espera la imagen generada (>=400px dentro del chat, estable ~4s) -> la baja.
Si la UI cambió y no detecta imagen, cae a --grab: el usuario genera a mano.
"""
import argparse
import base64
import json
import sys
import time
from pathlib import Path

CONFIG = Path.home() / ".pixel-art" / "config.json"
PROFILE = Path.home() / ".pixel-art" / "browser-profile"

PROVIDERS = {
    "gemini": {
        "url": "https://gemini.google.com/app",
        "composer": ["div[contenteditable='true']", "rich-textarea [contenteditable='true']",
                     "textarea"],
    },
    "chatgpt": {
        "url": "https://chatgpt.com/",
        "composer": ["#prompt-textarea", "div[contenteditable='true']", "textarea"],
    },
}

# Solo imágenes grandes DENTRO del área de conversación (nunca avatares/nav).
SNAP_JS = """() => {
  const scoped = [...document.querySelectorAll(
    'main img, article img, [data-message-author-role] img, ' +
    '[class*="message"] img, [class*="conversation"] img, [class*="turn"] img')];
  const els = scoped.length ? scoped : [...document.querySelectorAll('img')];
  return els.map(i => ({src: i.src, w: i.naturalWidth}))
    .filter(o => o.src && o.w >= 400 &&
      (o.src.startsWith('blob:') || o.src.startsWith('data:image') ||
       /oaiusercontent|file-service|backend-api|estuary|ggpht|googleusercontent/.test(o.src)) &&
      !/avatar|profile|userinfo|logo|icon/i.test(o.src))
    .map(o => o.src);
}"""

LOGIN_JS = """() => [...document.querySelectorAll('button, a, [role="button"]')]
  .some(e => /^(log in|sign up|sign in|iniciar sesi|crear cuenta)/i
    .test((e.innerText || e.textContent || '').trim()))"""

FETCH_BLOB_JS = """async (src) => {
  const r = await fetch(src);
  const b = await r.blob();
  return await new Promise(res => {
    const fr = new FileReader();
    fr.onload = () => res(fr.result);
    fr.readAsDataURL(b);
  });
}"""


def load_config():
    try:
        return json.loads(CONFIG.read_text())
    except Exception:
        return {}


def launch(p, cfg):
    profile = cfg.get("browser_profile") or str(PROFILE)
    Path(profile).mkdir(parents=True, exist_ok=True)
    kwargs = dict(user_data_dir=profile, headless=False, viewport=None,
                  args=["--start-maximized",
                        "--disable-blink-features=AutomationControlled"])
    try:
        return p.chromium.launch_persistent_context(channel="chrome", **kwargs)
    except Exception:
        return p.chromium.launch_persistent_context(**kwargs)


def wait_composer(page, sels, timeout_s):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        for sel in sels:
            loc = page.locator(sel).first
            try:
                if loc.count() and loc.is_visible(timeout=300):
                    return loc
            except Exception:
                pass
        time.sleep(1.5)
    return None


def login_visible(page):
    try:
        return bool(page.evaluate(LOGIN_JS))
    except Exception:
        return False


def wait_logged_in(page, timeout_s=600):
    """Espera a que NO haya botones de login/signup visibles."""
    deadline = time.time() + timeout_s
    announced = False
    while time.time() < deadline:
        if not login_visible(page):
            return True
        if not announced:
            print("⚠️  Parece que NO hay sesión iniciada: entrá a la ventana del "
                  "navegador y logueate (ChatGPT/Gemini). Espero hasta 10 min...")
            announced = True
        elif int(time.time()) % 30 < 3:
            print("...siguiendo esperando el login en la ventana...")
        time.sleep(2)
    return False


def snapshot(page):
    try:
        return set(page.evaluate(SNAP_JS))
    except Exception:
        return set()


def new_images(page, before):
    try:
        return [s for s in page.evaluate(SNAP_JS) if s not in before]
    except Exception:
        return []


def save_src(ctx, page, src, out):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if src.startswith("data:image"):
        header, b64 = src.split(",", 1)
        ext = "png" if "png" in header else ("jpg" if "jpeg" in header or "jpg" in header else "webp")
        if out.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
            out = out.with_suffix("." + ext)
        out.write_bytes(base64.b64decode(b64))
    elif src.startswith("blob:"):
        data_url = page.evaluate(FETCH_BLOB_JS, src)
        _, b64 = data_url.split(",", 1)
        out.write_bytes(base64.b64decode(b64))
    else:
        resp = ctx.request.get(src, timeout=60000)
        if not resp.ok:
            raise RuntimeError(f"GET {src[:80]} -> {resp.status}")
        ext = ".png"
        ct = resp.headers.get("content-type", "")
        if "jpeg" in ct or "jpg" in ct:
            ext = ".jpg"
        elif "webp" in ct:
            ext = ".webp"
        if out.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
            out = out.with_suffix(ext)
        out.write_bytes(resp.body())
    print(f"imagen guardada en {out}")


def pick_largest(page, srcs):
    best, best_w = None, 0
    for s in srcs:
        try:
            w = page.evaluate(
                "(src) => { const i = [...document.querySelectorAll('img')]"
                ".find(i => i.src === src); return i ? i.naturalWidth : 0; }", s)
        except Exception:
            w = 0
        if w > best_w:
            best, best_w = s, w
    return best or (srcs[0] if srcs else None)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--provider", choices=sorted(PROVIDERS), required=True)
    p.add_argument("--prompt")
    p.add_argument("--prompt-file")
    p.add_argument("--image", action="append", default=[])
    p.add_argument("--out", required=True)
    p.add_argument("--timeout", type=int, default=300)
    p.add_argument("--grab", action="store_true",
                   help="no manda nada: espera a que el usuario genere a mano")
    a = p.parse_args()

    from playwright.sync_api import sync_playwright

    cfg = load_config()
    prov = PROVIDERS[a.provider]
    prompt = a.prompt or (Path(a.prompt_file).read_text() if a.prompt_file else None)
    if not a.grab and not prompt:
        sys.exit("error: pasá --prompt/--prompt-file (o --grab para modo manual)")

    with sync_playwright() as pw:
        ctx = launch(pw, cfg)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        print(f"[{a.provider}] abriendo {prov['url']} — si pide login, entrá en la ventana")
        try:
            page.goto(prov["url"], wait_until="commit", timeout=90000)
        except Exception as e:
            print(f"aviso: goto lento ({e}); sigo esperando el composer igual")
        composer = wait_composer(page, prov["composer"], timeout_s=240)
        if not composer:
            print("error: no apareció el composer en 4 min. ¿Sesión iniciada? Reintentá.")
            ctx.close()
            sys.exit(3)
        print("composer listo")

        if not wait_logged_in(page):
            print("timeout esperando login. ¿Entraste a la ventana?")
            ctx.close()
            sys.exit(3)
        print("sesión verificada (sin botones de login)")

        before = snapshot(page)

        send_time = time.time()
        if not a.grab:
            # 1) tipear primero: el botón "+" está disabled hasta que el
            #    composer tiene texto. El input de la home se desmonta sin
            #    parar (React) → foco por JS, que no espera estabilidad.
            composer = None
            for _ in range(5):
                composer = wait_composer(page, prov["composer"], timeout_s=15)
                try:
                    composer.evaluate("el => el.focus()")
                    break
                except Exception:
                    time.sleep(1)
            try:
                composer.evaluate("el => el.focus()")
                # limpiar draft viejo (la web persiste borradores entre sesiones)
                page.keyboard.press("Meta+A")
                page.keyboard.press("Delete")
                # tipeo real línea por línea; Shift+Enter = newline sin submit,
                # así el prompt multi-línea llega como UN solo mensaje
                lines = prompt.split("\n")
                for i, line in enumerate(lines):
                    if line:
                        page.keyboard.type(line, delay=1)
                    if i < len(lines) - 1:
                        page.keyboard.press("Shift+Enter")
                time.sleep(0.5)
                typed = composer.evaluate("(el) => (el.innerText || el.value || '').length")
                if typed < len(prompt) * 0.9:
                    print(f"aviso: texto corto ({typed}/{len(prompt)}), reintento")
                    page.keyboard.press("Meta+A")
                    page.keyboard.press("Delete")
                    for i, line in enumerate(lines):
                        if line:
                            page.keyboard.type(line, delay=1)
                        if i < len(lines) - 1:
                            page.keyboard.press("Shift+Enter")
                # 2) recién con texto, "+" se habilita: abrir menú y adjuntar
                for img in a.image:
                    try:
                        plus = page.locator(
                            "button[aria-label*='Add files' i], button[aria-label*='attach' i],"
                            " button[aria-label*='add' i], button[data-testid*='plus' i]").first
                        plus.click(timeout=8000)
                        time.sleep(0.6)
                        page.locator("[role='menuitem'], [role='option']").filter(
                            has_text="hoto|file|photo|archivo|imagen").first.click(timeout=3000)
                        fin = page.locator("input[type='file']").first
                        fin.wait_for(state="attached", timeout=8000)
                        fin.set_input_files(img)
                        time.sleep(4)  # esperar la subida
                        print(f"adjuntado {img}")
                    except Exception as e:
                        print(f"aviso: no pude adjuntar {img}: {e}")
                # 3) esperar a que la subida termine (preview visible) y enviar
                time.sleep(1)
                page.keyboard.press("Enter")
                print("prompt enviado; esperando imagen...")
                send_time = time.time()
                # ChatGPT virtualiza el historial: las imágenes viejas se re-montan
                # con otro src al scrollear y parecen "nuevas". Scrollear al fondo
                # y re-tomar el baseline para excluirlas.
                time.sleep(1.5)
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                time.sleep(0.5)
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                before = imgs(page)
            except Exception as e:
                print(f"aviso: falló el envío automático ({e}); terminá a mano en la ventana")
        else:
            print("MODO GRAB: generá la imagen a mano en la ventana; la capturo apenas aparezca.")

        # esperar imagen estable: una candidata tiene que verse en 2 polls seguidos
        deadline = time.time() + (a.timeout if not a.grab else max(a.timeout, 600))
        pending = {}
        while time.time() < deadline:
            now = time.time()
            # no aceptar nada antes de 8s post-envío
            if not a.grab and now - send_time < 8:
                time.sleep(2.5)
                continue
            # si ChatGPT sigue generando (botón Stop visible), todavía no es
            # momento de descargar — esperar a que termine del todo
            if not a.grab:
                try:
                    stop = page.locator("button[aria-label*='Stop' i], "
                                        "[data-testid*='stop' i]").first
                    if stop.count() and stop.is_visible(timeout=500):
                        time.sleep(2.5)
                        continue
                except Exception:
                    pass
            for s in new_images(page, before):
                pending.setdefault(s, now)
            ready = [s for s, t in pending.items() if now - t > 4]
            if ready:
                src = pick_largest(page, ready)
                if src:
                    try:
                        save_src(ctx, page, src, a.out)
                        ctx.close()
                        return
                    except Exception as e:
                        print(f"aviso: falló la descarga ({e}); reintentando")
                        before.add(src)
                        pending.pop(src, None)
            time.sleep(2.5)

        print("timeout: no se detectó imagen nueva. Si la UI cambió, usá --grab "
              "o revisá la ventana del navegador (¿llegó la respuesta de ChatGPT?).")
        ctx.close()
        sys.exit(2)


if __name__ == "__main__":
    main()
