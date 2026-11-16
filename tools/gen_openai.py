#!/usr/bin/env python3
"""
gen_openai.py — genera (o edita) una imagen con la API de OpenAI (gpt-image).

  python3 gen_openai.py --prompt "pixel art knight, 32x32" --out raw.png
  python3 gen_openai.py --prompt "same character, walking pose" --image ref.png --out f2.png

API key: --key > env OPENAI_API_KEY > ~/.pixel-art/config.json.
Modelo default: gpt-image-1 (cambiable con --model o config).
--size: 1024x1024 (default), 1536x1024, 1024x1536, auto.
"""
import argparse
import base64
import json
import mimetypes
import os
import sys
import urllib.request
import uuid
from pathlib import Path

CONFIG = Path.home() / ".pixel-art" / "config.json"
DEFAULT_MODEL = "gpt-image-1"


def load_config():
    try:
        return json.loads(CONFIG.read_text())
    except Exception:
        return {}


def api_key(cli_key, cfg):
    if cli_key:
        return cli_key
    if os.environ.get("OPENAI_API_KEY"):
        return os.environ["OPENAI_API_KEY"]
    keys = cfg.get("api_keys") or {}
    return keys.get("openai") or keys.get("chatgpt") or cfg.get("api_key")


def post_json(url, key, payload):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit(f"error HTTP {e.code}: {e.read()[:800].decode(errors='replace')}")


def post_multipart(url, key, fields, files):
    """fields: {name: str}; files: {name: path}. Devuelve JSON parseado."""
    boundary = "----px" + uuid.uuid4().hex
    body = bytearray()
    for name, val in fields.items():
        body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{val}\r\n".encode()
    for name, path in files.items():
        p = Path(path)
        mime = mimetypes.guess_type(p)[0] or "image/png"
        body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"; filename=\"{p.name}\"\r\nContent-Type: {mime}\r\n\r\n".encode()
        body += p.read_bytes() + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        url, data=bytes(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                 "Authorization": f"Bearer {key}"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit(f"error HTTP {e.code}: {e.read()[:800].decode(errors='replace')}")


def save_b64(b64, out):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(base64.b64decode(b64))
    print(f"imagen guardada en {out}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--prompt")
    p.add_argument("--prompt-file")
    p.add_argument("--image", action="append", default=[],
                   help="imagen de referencia -> usa /v1/images/edits (repetible)")
    p.add_argument("--out", required=True)
    p.add_argument("--model")
    p.add_argument("--size", default="1024x1024")
    p.add_argument("--key")
    a = p.parse_args()

    prompt = a.prompt or (Path(a.prompt_file).read_text() if a.prompt_file else None)
    if not prompt:
        sys.exit("error: pasá --prompt o --prompt-file")
    cfg = load_config()
    key = api_key(a.key, cfg)
    if not key:
        sys.exit("error: falta la API key de OpenAI (OPENAI_API_KEY, --key o config)")
    model = a.model or cfg.get("model_openai") or DEFAULT_MODEL

    if a.image:
        fields = {"model": model, "prompt": prompt, "size": a.size}
        files = {f"image[]": f for f in a.image}
        resp = post_multipart("https://api.openai.com/v1/images/edits", key, fields, files)
    else:
        resp = post_json("https://api.openai.com/v1/images/generations", key,
                         {"model": model, "prompt": prompt, "size": a.size, "n": 1})

    item = (resp.get("data") or [{}])[0]
    if item.get("b64_json"):
        save_b64(item["b64_json"], a.out)
    elif item.get("url"):
        req = urllib.request.Request(item["url"])
        data = urllib.request.urlopen(req, timeout=120).read()
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        print(f"imagen guardada en {out}")
    else:
        sys.exit("error: respuesta sin imagen: " + json.dumps(resp)[:800])


if __name__ == "__main__":
    main()
