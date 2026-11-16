#!/usr/bin/env python3
"""
gen_gemini.py — genera una imagen con la API de Gemini (nano banana / modelos de imagen).

  python3 gen_gemini.py --prompt "pixel art knight, 32x32" --out raw.png
  python3 gen_gemini.py --prompt-file prompt.txt --image ref.png --out raw.png --aspect 1:1

API key: --key > env GEMINI_API_KEY > ~/.pixel-art/config.json ("api_key" o
"api_keys"."gemini"). Modelo default: gemini-3-pro-image (Nano Banana Pro);
cambiable con --model o config (gemini-2.5-flash-image = nano banana original).
"""
import argparse
import base64
import json
import mimetypes
import os
import sys
import urllib.request
from pathlib import Path

CONFIG = Path.home() / ".pixel-art" / "config.json"
DEFAULT_MODEL = "gemini-3-pro-image"


def load_config():
    try:
        return json.loads(CONFIG.read_text())
    except Exception:
        return {}


def api_key(cli_key, cfg):
    if cli_key:
        return cli_key
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"]
    keys = cfg.get("api_keys") or {}
    return keys.get("gemini") or cfg.get("api_key")


def inline_part(path):
    mime = mimetypes.guess_type(path)[0] or "image/png"
    return {"inline_data": {"mime_type": mime,
                            "data": base64.b64encode(Path(path).read_bytes()).decode()}}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--prompt")
    p.add_argument("--prompt-file")
    p.add_argument("--image", action="append", default=[], help="imagen de referencia (repetible)")
    p.add_argument("--out", required=True)
    p.add_argument("--model")
    p.add_argument("--aspect", help="1:1, 16:9, 9:16, 4:3, 3:4, etc.")
    p.add_argument("--key")
    a = p.parse_args()

    prompt = a.prompt or (Path(a.prompt_file).read_text() if a.prompt_file else None)
    if not prompt:
        sys.exit("error: pasá --prompt o --prompt-file")
    cfg = load_config()
    key = api_key(a.key, cfg)
    if not key:
        sys.exit("error: falta la API key de Gemini (GEMINI_API_KEY, --key o config)")
    model = a.model or cfg.get("model") or DEFAULT_MODEL

    parts = [{"text": prompt}] + [inline_part(f) for f in a.image]
    body = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
    }
    if a.aspect:
        body["generationConfig"]["imageConfig"] = {"aspectRatio": a.aspect}

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            resp = json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit(f"error HTTP {e.code}: {e.read()[:800].decode(errors='replace')}")

    for cand in resp.get("candidates", []):
        for part in (cand.get("content") or {}).get("parts", []):
            data = (part.get("inlineData") or part.get("inline_data") or {}).get("data")
            mime = (part.get("inlineData") or part.get("inline_data") or {}).get("mimeType") \
                or (part.get("inlineData") or part.get("inline_data") or {}).get("mime_type") or "image/png"
            if data:
                ext = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}.get(mime, "png")
                out = Path(a.out)
                if out.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                    out = out.with_suffix("." + ext)
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(base64.b64decode(data))
                print(f"imagen guardada en {out} ({mime})")
                return
    sys.exit("error: la respuesta no trajo imagen. Candidatos: "
             + json.dumps(resp.get("candidates", []))[:800])


if __name__ == "__main__":
    main()
