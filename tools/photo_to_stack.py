#!/usr/bin/env python3
"""
photo_to_stack.py — pipeline completo de la skill pixel-art:
referencia (foto y/o descripción) -> 4 vistas ortográficas 2x2 -> slices.png + meta.json

Reutiliza el backend configurado en ~/.pixel-art/config.json (ChatGPT/Gemini web vía
gen_native.py o API vía gen_gemini.py / gen_openai.py) y corta las capas con
views_to_slices.py a resolución pixel-art nativa (estilo SpriteCook).

Uso:
  # Desde foto + descripción:
  python3 photo_to_stack.py --image foto.jpg --desc "Air Jordan 1 High green black white" \
      --out-dir assets/zapas/j1-verde

  # Solo desde descripción (ej. auto estilo SpriteCook):
  python3 photo_to_stack.py --desc "small blue 90s sports race car with white center stripe" \
      --size 43 --out-dir assets/autos/gt90

  # Re-procesar un turnaround ya generado (0 llamadas a IA):
  python3 photo_to_stack.py --from-views raw.png --size 52 --out-dir assets/zapas/j1-verde
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = Path.home() / ".pixel-art" / "config.json"


def build_prompt(desc: str, has_ref: bool, size: int) -> str:
    ref_clause = (
        "Redraw the exact object shown in the attached reference photo — preserve its "
        "exact color blocking, panels, sole/wheels, logos/stripes and proportions. "
        if has_ref else ""
    )
    return (
        f"{ref_clause}"
        f"Orthographic model sheet of one {desc}, four views in a clean 2x2 grid:\n"
        "Top-left: TOP view looking straight down from above, front/nose/toe pointing DOWN.\n"
        "Top-right: SIDE profile view, front/nose/toe pointing LEFT, flat horizontal base.\n"
        "Bottom-left: FRONT view looking straight at the front.\n"
        "Bottom-right: BACK view looking straight at the back/heel/tail.\n"
        "Strictly orthographic flat views: NO perspective, NO tilt, NO three-quarter angle. "
        "Exact same scale across views so length, width and height match between views. "
        "16-bit chunky pixel art style, bold 1px dark outline around each view, solid flat "
        "color fills, 2-3 flat shade tones, crisp hard pixel edges, NO anti-aliasing, "
        "NO gradients, NO drop shadows, NO ground plane, NO labels, NO text, NO grid lines. "
        f"Generous empty space between the four views on a solid flat #FF00FF pure magenta "
        f"background. Low-resolution pixel art, longest side about {size} art pixels."
    )


def load_cfg():
    if CONFIG.exists():
        try:
            return json.loads(CONFIG.read_text())
        except Exception:
            pass
    return {"backend": "browser", "provider": "chatgpt"}


def run_generation(prompt_file: Path, image_path: str | None, raw_out: Path, provider_override: str | None):
    cfg = load_cfg()
    backend = cfg.get("backend", "browser")
    provider = provider_override or cfg.get("provider", "chatgpt")

    if backend == "api" and provider == "gemini":
        cmd = [sys.executable, str(HERE / "gen_gemini.py"),
               "--prompt-file", str(prompt_file), "--out", str(raw_out), "--aspect", "1:1"]
        if image_path:
            cmd += ["--image", image_path]
    elif backend == "api" and provider == "openai":
        cmd = [sys.executable, str(HERE / "gen_openai.py"),
               "--prompt", prompt_file.read_text(), "--out", str(raw_out)]
        if image_path:
            cmd += ["--image", image_path]
    else:
        prov = "gemini" if provider == "gemini" else "chatgpt"
        cmd = [sys.executable, str(HERE / "gen_native.py"),
               "--provider", prov, "--prompt-file", str(prompt_file), "--out", str(raw_out)]
        if image_path:
            cmd += ["--image", image_path]

    print("→ Generando turnaround 2x2:", " ".join(cmd[:4]), "...")
    res = subprocess.run(cmd)
    if res.returncode != 0 or not raw_out.exists():
        sys.exit("ERROR: falló la generación del turnaround 2x2.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--desc", default="", help="descripción breve del objeto/zapatilla/auto")
    ap.add_argument("--image", help="foto de referencia opcional (obligatoria si se pasa, aborta si no existe)")
    ap.add_argument("--from-views", help="usar un turnaround 2x2 existente sin llamar a IA")
    ap.add_argument("--out-dir", required=True, help="carpeta destino (escribe turnaround.png, slices.png, meta.json)")
    ap.add_argument("--size", type=int, default=52, help="largo objetivo en px de arte (default 52; autos ~43)")
    ap.add_argument("--colours", type=int, default=20)
    ap.add_argument("--shade", type=float, default=0.22)
    ap.add_argument("--top-nose", choices=["auto", "up", "down"], default="down",
                    help="orientación del frente en la vista TOP (el prompt pide 'down')")
    ap.add_argument("--side-nose", choices=["left", "right"], default="left")
    ap.add_argument("--order", help="orden opcional top,side,front,back ej '0,1,2,3'")
    ap.add_argument("--provider", choices=["chatgpt", "gemini", "openai"], help="override de provider")
    a = ap.parse_args()

    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    turnaround = out_dir / "turnaround.png"
    slices_png = out_dir / "slices.png"
    meta_json = out_dir / "meta.json"

    if a.from_views:
        src_views = Path(a.from_views)
        if not src_views.exists():
            sys.exit(f"ERROR: no existe {src_views}")
        if src_views.resolve() != turnaround.resolve():
            shutil.copy2(src_views, turnaround)
    else:
        if not a.desc.strip():
            sys.exit("ERROR: pasá --desc (o --from-views para reutilizar un turnaround).")
        if a.image and not Path(a.image).exists():
            sys.exit(f"ERROR: la foto de referencia no existe: {a.image}")
        prompt_txt = out_dir / "prompt.txt"
        prompt_txt.write_text(build_prompt(a.desc.strip(), bool(a.image), a.size) + "\n")
        run_generation(prompt_txt, a.image, turnaround, a.provider)

    cmd_slice = [
        sys.executable, str(HERE / "views_to_slices.py"),
        str(turnaround), str(slices_png),
        "--key", "auto",
        "--size", str(a.size),
        "--colours", str(a.colours),
        "--shade", str(a.shade),
        "--top-nose", a.top_nose,
        "--side-nose", a.side_nose,
        "--fill",
        "--meta", str(meta_json),
    ]
    if a.order:
        cmd_slice += ["--order", a.order]
    print("→ Cortando slices:", " ".join(cmd_slice[2:6]), "...")
    res = subprocess.run(cmd_slice)
    if res.returncode != 0 or not slices_png.exists():
        sys.exit("ERROR: views_to_slices.py falló — revisá turnaround.png (debe tener 4 vistas separadas).")

    meta = json.loads(meta_json.read_text())
    print(f"✓ Stack listo: {meta['slices']} slices de {meta['slice_w']}×{meta['slice_h']} px en {slices_png}")


if __name__ == "__main__":
    main()
