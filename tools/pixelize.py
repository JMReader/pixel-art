#!/usr/bin/env python3
"""
pixelize.py — convierte una imagen generada por IA en un sprite sheet de pixel art limpio.

Pipeline: quita el fondo (chroma key por flood-fill o color liso de las esquinas),
corta las celdas del sheet, ajusta cada frame a un lienzo fijo, cuantiza todo el
sheet a una paleta compartida y fuerza alpha binario. Nunca estira: reescala con
NEAREST preservando aspecto y respeta el anchor (default bottom-center, ideal para
personajes que "paran" sobre el piso).

Uso:
  # Sheet ya viene en grilla (el agente cuenta las celdas mirando la imagen):
  python3 pixelize.py raw.png salida --cols 4 --rows 2 --size 32

  # Detección automática de celdas por gutters vacíos de alpha:
  python3 pixelize.py raw.png salida --auto --size 32

  # Fondo: --key auto (default, estima el color desde las 4 esquinas),
  #        --key '#FF00FF', --key none para saltear el keying.
  python3 pixelize.py raw.png salida --cols 4 --rows 2 --size 32 --key '#00FF00' --colors 12
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


def hex_to_rgb(s):
    s = s.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def _flood_key(arr, seeds, ref, thresh):
    """Inunda con flood-fill desde `seeds` (x,y) todo lo parecido a `ref`.
    Devuelve máscara bool de los píxeles a transparentar."""
    h, w = arr.shape[:2]
    work = Image.fromarray(arr[..., :3]).copy()
    orig = np.array(work)
    used = False
    for cx, cy in seeds:
        if not (0 <= cx < w and 0 <= cy < h):
            continue
        corner = orig[cy, cx]
        if np.abs(corner.astype(int) - ref.astype(int)).max() > thresh * 1.5:
            continue
        sentinel = tuple(int(255 - int(v)) for v in corner)
        try:
            ImageDraw.floodfill(work, (cx, cy), sentinel, thresh=thresh)
            used = True
        except Exception:
            pass
    if not used:
        return np.zeros((h, w), bool)
    return np.any(np.array(work) != orig, axis=2)


def remove_background(im, key, thresh):
    """Devuelve imagen RGBA con alpha=0 en la región de fondo conectada a las
    esquinas. `key`: 'auto' (color mediano de las 4 esquinas), '#RRGGBB' o 'none'."""
    if key == "none":
        return im
    arr = np.array(im.convert("RGBA"))
    h, w = arr.shape[:2]
    seeds = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]
    corner_cols = [arr[y, x, :3] for x, y in seeds]
    ref = np.array(hex_to_rgb(key)) if key != "auto" else \
        np.median(np.array(corner_cols), axis=0)
    mask = _flood_key(arr, seeds, ref, thresh)
    if not mask.any():
        return im.convert("RGBA")
    out = arr.copy()
    out[mask, 3] = 0
    return Image.fromarray(out, "RGBA")


def key_enclosed(cell, thresh):
    """Keying por celda: si la celda tiene un fondo liso ENCERRADO (tarjeta que
    no llega al borde de la imagen, típico cuando el modelo ignora el chroma key
    y pone fondo crema/blanco por frame), lo transparenta inundando desde las
    esquinas de la celda. No-op si las esquinas no son opacas y parecidas."""
    arr = np.array(cell.convert("RGBA"))
    h, w = arr.shape[:2]
    ins = max(2, min(h, w) // 25)
    seeds = [(ins, ins), (w - 1 - ins, ins), (ins, h - 1 - ins), (w - 1 - ins, h - 1 - ins)]
    cols = [arr[y, x, :3] for x, y in seeds if arr[y, x, 3] > 0]
    if len(cols) < 3:
        return cell
    ref = np.median(np.array(cols), axis=0)
    if np.abs(np.array(cols) - ref).max() > thresh:
        return cell
    mask = _flood_key(arr, seeds, ref, thresh)
    if not mask.any():
        return cell
    out = arr.copy()
    out[mask, 3] = 0
    return Image.fromarray(out, "RGBA")


def grid_cells(im, cols, rows, auto, min_gutter=6):
    """Devuelve (cells, ncols, nrows): lista de (x0,y0,x1,y1) en px de imagen."""
    w, h = im.size
    if cols and rows:
        cw, ch = w / cols, h / rows
        cells = [(int(i * cw), int(j * ch), int((i + 1) * cw), int((j + 1) * ch))
                 for j in range(rows) for i in range(cols)]
        return cells, cols, rows
    if not auto:
        sys.exit("error: pasá --cols y --rows, o --auto para detectar celdas por gutters")
    a = np.array(im)[..., 3]

    def empty_runs(has):
        """Tramos (i,j) de columnas/filas totalmente vacías."""
        out, i, n = [], 0, len(has)
        while i < n:
            if not has[i]:
                j = i
                while j < n and not has[j]:
                    j += 1
                out.append((i, j))
                i = j
            else:
                i += 1
        return out

    def runs(has):
        """Tramos de contenido. Los gutters reales de un sheet son mucho más
        anchos que los huecos internos del sprite (espada, hueco entre piernas):
        el umbral se adapta al gutter más ancho detectado."""
        gaps = [j - i for i, j in empty_runs(has) if j - i >= 2]
        if not gaps:
            return [(0, len(has))]
        thr = min_gutter if min_gutter else max(6, int(0.2 * max(gaps)))
        filled = has.copy()
        for i, j in empty_runs(has):
            if j - i < thr:
                filled[i:j] = True
        out, i, n = [], 0, len(has)
        while i < n:
            if filled[i]:
                j = i
                while j < n and filled[j]:
                    j += 1
                out.append((i, j))
                i = j
            else:
                i += 1
        return out

    col_has = a.sum(axis=0) > 0
    row_has = a.sum(axis=1) > 0
    xs, ys = runs(col_has), runs(row_has)
    cells = [(x0, y0, x1, y1) for y0, y1 in ys for x0, x1 in xs]
    if len(cells) < 2:
        sys.exit("error: --auto no encontró gutters; pasá --cols y --rows contando las celdas")
    return cells, len(xs), len(ys)


def fit_frame(cell, fw, fh, pad, anchor):
    """Recorta el contenido visible de la celda y lo ajusta al lienzo fw×fh."""
    a = np.array(cell)
    ys, xs = np.nonzero(a[..., 3] > 8)
    frame = Image.new("RGBA", (fw, fh), (0, 0, 0, 0))
    if len(xs) == 0:
        return frame  # celda vacía: frame transparente
    crop = cell.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
    bw, bh = crop.size
    aw, ah = fw - 2 * pad, fh - 2 * pad
    s = min(aw / bw, ah / bh)
    nw, nh = max(1, round(bw * s)), max(1, round(bh * s))
    crop = crop.resize((nw, nh), Image.NEAREST)
    x = pad + (aw - nw) // 2
    y = pad + (ah - nh) if anchor == "bottom" else pad + (ah - nh) // 2
    frame.paste(crop, (x, y), crop)
    return frame


def shared_palette(pixels, n):
    """Cuantiza los colores opacos a n colores (median cut, sin dithering).
    Devuelve array (n,3)."""
    px = np.unique(pixels // 6 * 6 + 3, axis=0).astype(np.uint8)
    if len(px) <= n:
        pal = px
    else:
        src = Image.fromarray(px.reshape(1, -1, 3), "RGB").quantize(
            n, method=Image.MEDIANCUT, dither=Image.NONE)
        pal = np.array(src.getpalette()[:n * 3], dtype=np.uint8).reshape(-1, 3)
    while len(pal) < n:
        pal = np.vstack([pal, pal[-1:]])
    return pal[:n]


def quantize_rgba(im, n):
    """Mapea cada píxel opaco al color de paleta más cercano; alpha queda 0/255."""
    arr = np.array(im.convert("RGBA"))
    opaque = arr[..., 3] > 0
    if n <= 0 or not opaque.any():
        arr[..., 3] = np.where(opaque, 255, 0)
        return Image.fromarray(arr, "RGBA")
    ys, xs = np.nonzero(opaque)
    pix = arr[ys, xs, :3].astype(np.int32)
    if len(pix) > 200_000:  # submuestreo para la paleta
        step = int(np.ceil(len(pix) / 200_000))
        pal = shared_palette(pix[::step], n)
    else:
        pal = shared_palette(pix, n)
    out = np.zeros_like(arr)
    palf = pal.astype(np.int32)
    for i in range(0, len(pix), 65536):
        chunk = pix[i:i + 65536]
        d = ((chunk[:, None, :] - palf[None, :, :]) ** 2).sum(-1)
        idx = d.argmin(1)
        out[ys[i:i + 65536], xs[i:i + 65536], :3] = pal[idx]
    out[..., 3] = np.where(opaque, 255, 0)
    return Image.fromarray(out, "RGBA")


def main():
    p = argparse.ArgumentParser(description="Imagen IA -> sprite sheet de pixel art")
    p.add_argument("src")
    p.add_argument("outdir")
    p.add_argument("--cols", type=int)
    p.add_argument("--rows", type=int)
    p.add_argument("--auto", action="store_true", help="detectar celdas por gutters de alpha")
    p.add_argument("--min-gutter", type=int, default=0,
                   help="forzar ancho mínimo de gutter para --auto (0 = adaptativo)")
    p.add_argument("--size", type=int, default=32, help="lado del frame en px (default 32)")
    p.add_argument("--w", type=int, help="ancho de frame (default = --size)")
    p.add_argument("--h", type=int, help="alto de frame (default = --size)")
    p.add_argument("--key", default="auto", help="auto | #RRGGBB | none (default auto)")
    p.add_argument("--key-thresh", type=int, default=48)
    p.add_argument("--colors", type=int, default=16, help="colores de paleta (0 = sin cuantizar)")
    p.add_argument("--pad", type=int, default=1, help="margen transparente dentro del frame")
    p.add_argument("--anchor", choices=["bottom", "center"], default="bottom")
    p.add_argument("--name", default="sprite")
    a = p.parse_args()

    if bool(a.cols) != bool(a.rows) and not a.auto:
        sys.exit("error: --cols y --rows van juntos")
    fw, fh = a.w or a.size, a.h or a.size

    im = Image.open(a.src).convert("RGBA")
    im = remove_background(im, a.key, a.key_thresh)
    cells, ncols, nrows = grid_cells(im, a.cols, a.rows, a.auto, a.min_gutter)

    sheet = Image.new("RGBA", (ncols * fw, nrows * fh), (0, 0, 0, 0))
    frames_dir = Path(a.outdir) / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    for i, (x0, y0, x1, y1) in enumerate(cells):
        cell = im.crop((x0, y0, x1, y1))
        if a.key != "none":
            cell = key_enclosed(cell, a.key_thresh)
        fr = fit_frame(cell, fw, fh, a.pad, a.anchor)
        cx, cy = (i % ncols) * fw, (i // ncols) * fh
        sheet.paste(fr, (cx, cy), fr)
        fr.save(frames_dir / f"frame_{i:02d}.png")

    sheet = quantize_rgba(sheet, a.colors)
    Path(a.outdir).mkdir(parents=True, exist_ok=True)
    sheet_path = Path(a.outdir) / "sheet.png"
    sheet.save(sheet_path)
    manifest = {
        "name": a.name,
        "cols": ncols, "rows": nrows, "frames": len(cells),
        "frame_w": fw, "frame_h": fh, "anchor": a.anchor,
        "fps_default": 8, "durations_ms": None,
        "source": str(Path(a.src).resolve()),
        "sheet": "sheet.png",
    }
    (Path(a.outdir) / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"{len(cells)} frames de {fw}x{fh} -> {sheet_path} ({ncols}x{nrows})")


if __name__ == "__main__":
    main()
