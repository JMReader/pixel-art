#!/usr/bin/env python3
"""
views_to_slices.py — sprite stacking: convierte cuatro vistas planas de un objeto
(top, side, front, back) en una hoja de slices para pseudo-3D en pixel art.

  python views_to_slices.py car_views.png car_slices.png --shade 0.25

La hoja tiene cuatro dibujos: la vista top (la más alta), la vista lateral (la más
ancha), y luego front y back en orden de lectura. La vista lateral debe mirar a la
izquierda (--side-nose right si no); la vista top se rota para que coincida, así sus
ventanas quedan sobre la parte alta de la lateral. Escribe una fila de slices, el
slice del suelo a la izquierda, todos del tamaño de la vista top.

Fuente: https://www.spritecook.ai/blog/sprite-stacking-pixel-art (código probado
por los autores en Python + Godot). Requiere Pillow y numpy.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


def key_background(im, key="auto", thresh=60):
    """Si la hoja viene opaca de IA (#FF00FF, #00FF00 o fondo liso), transparenta
    el fondo por flood-fill desde las 4 esquinas y limpia el halo magenta/verde."""
    arr = np.array(im.convert("RGBA"))
    if key == "none":
        return arr
    h, w = arr.shape[:2]
    seeds = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]
    if key == "auto" and all(arr[y, x, 3] == 0 for x, y in seeds):
        return arr  # ya viene con alpha limpio
    if key == "auto":
        opaque = [arr[y, x, :3] for x, y in seeds if arr[y, x, 3] > 0]
        if not opaque:
            return arr
        ref = np.median(np.array(opaque), axis=0)
    else:
        s = key.lstrip("#")
        ref = np.array([int(s[i:i + 2], 16) for i in (0, 2, 4)], float)
    work = Image.fromarray(arr[..., :3]).copy()
    orig = np.array(work)
    sentinel = tuple(int(255 - int(v)) for v in ref)
    for cx, cy in seeds:
        if np.abs(orig[cy, cx].astype(float) - ref).max() <= thresh * 1.5:
            try:
                ImageDraw.floodfill(work, (cx, cy), sentinel, thresh=thresh)
            except Exception:
                pass
    bg = np.any(np.array(work) != orig, axis=2)
    # despill de halo magenta (#FF00FF) o verde puro (#00FF00) pegado al fondo
    r, g, b = arr[..., 0].astype(int), arr[..., 1].astype(int), arr[..., 2].astype(int)
    if ref[0] > 180 and ref[2] > 180 and ref[1] < 90:
        fringe = (r > 105) & (b > 105) & (r - g > 42) & (b - g > 42)
        bg = bg | fringe
    elif ref[1] > 180 and ref[0] < 90 and ref[2] < 90:
        fringe = (g > 115) & (g - r > 45) & (g - b > 45)
        bg = bg | fringe
    arr[bg, 3] = 0
    return arr


def find_views(sheet, order=None):
    """the drawings on the sheet, biggest first four, in reading order (rows, then left to right)"""
    solid = sheet[..., 3] >= 128
    grown = solid.copy()
    for _ in range(2):                                   # pixels 2 apart still count as one drawing
        g = grown.copy()
        g[1:] |= grown[:-1]; g[:-1] |= grown[1:]; g[:, 1:] |= grown[:, :-1]; g[:, :-1] |= grown[:, 1:]
        grown = g
    seen = np.zeros(solid.shape, bool)
    boxes = []
    for y0, x0 in zip(*np.nonzero(grown)):
        if seen[y0, x0]:
            continue
        stack, ys, xs = [(y0, x0)], [], []
        seen[y0, x0] = True
        while stack:
            y, x = stack.pop()
            ys.append(y); xs.append(x)
            for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= yy < solid.shape[0] and 0 <= xx < solid.shape[1] and grown[yy, xx] and not seen[yy, xx]:
                    seen[yy, xx] = True
                    stack.append((yy, xx))
        if len(ys) > 40:
            boxes.append((min(xs), min(ys), max(xs) + 1, max(ys) + 1))
    big = max((b[2] - b[0]) * (b[3] - b[1]) for b in boxes)
    boxes = [b for b in boxes if (b[2] - b[0]) * (b[3] - b[1]) >= 0.2 * big]      # drop labels and spec kits
    boxes.sort(key=lambda b: (round((b[1] + b[3]) / 2 / (sheet.shape[0] / 2.2)), b[0]))
    assert len(boxes) == 4, f"found {len(boxes)} drawings, expected top, side, front and back"
    views = []
    for x0, y0, x1, y1 in boxes:
        v = sheet[y0:y1, x0:x1].copy()
        ys, xs = np.nonzero(v[..., 3] >= 128)
        v = v[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        v[..., 3] = np.where(v[..., 3] >= 128, 255, 0)
        views.append(v)

    if order:
        # order = posiciones top,side,front,back en orden de lectura, ej '3,2,0,1'
        # (el auto-detect está pensado para coches; personajes suelen necesitarlo)
        idx = [int(x) for x in order.split(",")]
        assert sorted(idx) == [0, 1, 2, 3]
        return [views[i] for i in idx]
    # the top view is the tallest drawing, the side view the widest; front and back keep reading order
    top = max(views, key=lambda v: v.shape[0] / v.shape[1])
    side = max((v for v in views if v is not top), key=lambda v: v.shape[1] / v.shape[0])
    return [top, side] + [v for v in views if v is not top and v is not side]


def strip_outline(v, dark=70):
    """a dark pixel on the edge of a drawing is its outline: give it the colour of the pixel inside it"""
    m = v[..., 3] > 0
    pad = np.pad(m, 1)
    edge = m & ~(pad[:-2, 1:-1] & pad[2:, 1:-1] & pad[1:-1, :-2] & pad[1:-1, 2:])
    line = edge & (v[..., :3].astype(int).sum(-1) / 3 < dark)
    out = v.copy()
    for y, x in zip(*np.nonzero(line)):
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            yy, xx = y + dy, x + dx
            if 0 <= yy < m.shape[0] and 0 <= xx < m.shape[1] and m[yy, xx] and not line[yy, xx]:
                out[y, x] = v[yy, xx]
                break
    return out


def one_palette(views, n):
    """map every view onto one shared palette of n colours, no dithering"""
    px = np.concatenate([v[v[..., 3] > 0][:, :3] for v in views])
    px = np.unique(px // 6 * 6 + 3, axis=0).astype(np.uint8)
    pal = Image.fromarray(px.reshape(1, -1, 3), "RGB").quantize(n, method=Image.MEDIANCUT, dither=Image.NONE)
    pal = np.array(pal.getpalette()[:n * 3]).reshape(-1, 3)
    out = []
    for v in views:
        q = v.copy()
        q[..., :3] = pal[((v[..., None, :3].astype(int) - pal[None, None]) ** 2).sum(-1).argmin(-1)]
        out.append(q)
    return out


def fit(v, w, h):
    return np.array(Image.fromarray(v).resize((w, h), Image.NEAREST))


def edge_colour(view, row, i):
    """a side view's colour at (row, i), pulled inside that row's drawn span"""
    xs = np.nonzero(view[row, :, 3])[0]
    return None if len(xs) == 0 else view[row, min(max(i, xs[0]), xs[-1]), :3]


def carve(top, side, front, back, shade=0.0, fill=False, wall_depth=2, side_right=None):
    """top: (L, W). side: (H, L), column = y. front, back: (H, W). Row 0 of a side view is the top of the object.
    shade: how much darker the sides are than the tops, most at the ground (0 = no shading).
    Returns slices [z, y, x, rgba], z = 0 on the ground."""
    L, W = top.shape[:2]
    H = side.shape[0]
    sr = side if side_right is None else side_right
    occ = np.zeros((H, L, W), bool)
    for z in range(H):
        r = H - 1 - z
        along = (side[r, :, 3] > 0) | (sr[r, :, 3] > 0)              # over y
        across = (front[r, :, 3] > 0) | (back[r, :, 3] > 0)          # over x
        if fill:                                                     # vistas inconsistentes:
            along = along | np.roll(along, 1) | np.roll(along, -1)   # dilatar para rellenar bandas
            across = across | np.roll(across, 1) | np.roll(across, -1)
        occ[z] = (top[..., 3] > 0) & along[:, None] & across[None, :]
    vol = np.zeros((H, L, W, 4), np.uint8)

    covered = np.zeros((L, W), bool)                                 # something higher in this column
    for z in range(H - 1, -1, -1):
        r = H - 1 - z
        above = covered.copy()
        covered |= occ[z]

        # distance from each cell to the open air, going -x, +x, -y, +y: the nearest one is the face it shows
        o = occ[z]
        ix = np.arange(W)[None, :].repeat(L, 0)
        iy = np.arange(L)[:, None].repeat(W, 1)
        d = np.stack([
            ix - np.maximum.accumulate(np.where(~o, ix, -1), axis=1),
            np.minimum.accumulate(np.where(~o, ix, W)[:, ::-1], axis=1)[:, ::-1] - ix,
            iy - np.maximum.accumulate(np.where(~o, iy, -1), axis=0),
            np.minimum.accumulate(np.where(~o, iy, L)[::-1], axis=0)[::-1] - iy,
        ])
        face, depth = d.argmin(0), d.min(0)
        for y, x in zip(*np.nonzero(o)):
            if not above[y, x]:
                c = top[y, x, :3]                                    # seen from above
            elif depth[y, x] > wall_depth:                           # under a higher part: carry its colour down,
                c = vol[z + 1, y, x, :3]                             # it shows as the face below that part's edge
            else:
                f = face[y, x]
                c = (edge_colour(side, r, y) if f == 0 else edge_colour(sr, r, y) if f == 1
                     else edge_colour(back, r, x) if f == 2 else edge_colour(front, r, x))
                if c is None:
                    c = top[y, x, :3]
            if above[y, x] and depth[y, x] <= wall_depth and shade:  # a side face: darker, more so near the ground
                c = (np.asarray(c, float) * (1 - shade * (1 - z / max(H - 1, 1)) - shade * 0.4)).clip(0, 255)
            vol[z, y, x] = (*np.asarray(c, np.uint8), 255)
    return vol


def match_top(top, side):
    """'down' or 'up': which way round the top view puts its windows over the tall part of the side view"""
    tall = (fit(side, side.shape[1], side.shape[0])[..., 3] > 0).sum(0)
    tall = np.interp(np.linspace(0, len(tall) - 1, top.shape[0]), np.arange(len(tall)), tall) >= 0.8 * tall.max()
    dark = ((top[..., :3].astype(int).sum(-1) < 240) & (top[..., 3] > 0)).mean(1)
    return "down" if (dark * tall).sum() >= (dark[::-1] * tall).sum() else "up"


def views_to_slices(sheet, top_nose="auto", side_nose="left", colours=24, shade=0.0,
                    order=None, fill=False, size=52, wall_depth=3):
    raw_views = find_views(sheet, order)
    top0, side0, front0, back0 = raw_views
    L0, W0 = top0.shape[:2]
    # Hojas generadas por IA vienen en ~1024px con "píxeles gordos" de ~10px reales:
    # bajarlas a resolución pixel-art nativa (ej. L=52) ANTES de pelar el outline de 1px
    # evita que queden 9px de borde negro metidos adentro del volumen.
    if size and L0 > size:
        L = size
        W = max(8, round(W0 * L / L0))
        H = max(8, round(side0.shape[0] * L / side0.shape[1]))
        scaled = [fit(top0, W, L), fit(side0, L, H), fit(front0, W, H), fit(back0, W, H)]
    else:
        L, W = L0, W0
        H = round(side0.shape[0] * L / side0.shape[1])
        scaled = [top0, fit(side0, L, H), fit(front0, W, H), fit(back0, W, H)]

    top, side, front, back = one_palette([strip_outline(v) for v in scaled], colours)
    if side_nose == "left":
        side = side[:, ::-1]                                         # now column = y, front at the end
    if top_nose == "auto":
        top_nose = match_top(top, side)
    if top_nose == "up":
        top = top[::-1]
    return carve(top, side, front, back, shade, fill, wall_depth=wall_depth)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("sheet")
    p.add_argument("out")
    p.add_argument("--key", default="auto", help="chroma key del fondo: auto, #FF00FF, none")
    p.add_argument("--size", type=int, default=52,
                   help="largo máximo en px de arte (default 52; 0 = mantener tamaño crudo)")
    p.add_argument("--top-nose", choices=["auto", "up", "down"], default="auto")
    p.add_argument("--side-nose", choices=["left", "right"], default="left")
    p.add_argument("--colours", type=int, default=24)
    p.add_argument("--shade", type=float, default=0.22, help="darken the sides, 0.22-0.25 works great")
    p.add_argument("--wall-depth", type=int, default=3, help="grosor de pared lateral en px")
    p.add_argument("--order", help="posiciones top,side,front,back en orden de lectura, ej '3,2,0,1'")
    p.add_argument("--fill", action="store_true", help="dilatar máscaras 1px: rellena bandas en vistas inconsistentes")
    p.add_argument("--meta", help="ruta opcional donde guardar JSON con {slices, slice_w, slice_h}")
    a = p.parse_args()
    sheet = key_background(Image.open(a.sheet), key=a.key)
    vol = views_to_slices(sheet, a.top_nose, a.side_nose, a.colours, a.shade,
                          a.order, a.fill, size=a.size, wall_depth=a.wall_depth)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.concatenate(list(vol), axis=1)).save(a.out)
    meta = {"slices": int(len(vol)), "slice_w": int(vol.shape[2]), "slice_h": int(vol.shape[1])}
    if a.meta:
        Path(a.meta).write_text(json.dumps(meta, indent=2) + "\n")
    print(f"{meta['slices']} slices of {meta['slice_w']} x {meta['slice_h']} px -> {a.out}")


if __name__ == "__main__":
    main()
