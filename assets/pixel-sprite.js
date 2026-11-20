/* pixel-sprite.js — runtime mínimo para sprite sheets de pixel art en <canvas>.
 * Sin dependencias. Uso:
 *
 *   const spr = new PixelSprite({
 *     sheet: img,            // HTMLImageElement o canvas con el sheet
 *     frameW: 32, frameH: 32, cols: 6, rows: 1,
 *     animations: {
 *       idle: { frames: [0, 1], fps: 2, loop: 'loop' },
 *       walk: { frames: [2, 3, 4, 5], durations: [120, 120, 120, 120], loop: 'loop' },
 *       jump: { frames: [6, 7], loop: 'once' },
 *     },
 *     scale: 4,              // px de pantalla por px de arte
 *     anchor: 'bottom-center'// o 'center'
 *   });
 *   spr.play('walk');
 *   // en el game loop:
 *   spr.update(dtMs);
 *   spr.draw(ctx, x, y, { flip: dir < 0 });   // x,y = punto de anclaje en px de arte
 *
 * durations (ms por frame) pisa a fps — el timing no uniforme es lo que da vida.
 * loop: 'loop' (default) | 'once' (queda en el último frame) | 'pingpong'.
 *
 * SpriteStack (pseudo-3D por slices, de spritecook.ai/blog/sprite-stacking-pixel-art):
 *
 *   const stack = new SpriteStack({ sheet: slicesImg, slices: 15, sliceW: 24, sliceH: 43, scale: 8 });
 *   stack.draw(ctx, x, y, { turn: anguloRad });   // x,y = punto de contacto con el suelo
 */
'use strict';

class PixelSprite {
  constructor(o) {
    this.sheet = o.sheet;
    this.frameW = o.frameW;
    this.frameH = o.frameH;
    this.cols = o.cols || 1;
    this.rows = o.rows || 1;
    this.scale = o.scale || 4;
    this.anchor = o.anchor || 'bottom-center';
    this.anims = o.animations || {};
    if (!Object.keys(this.anims).length) {
      const frames = [];
      for (let i = 0; i < this.cols * this.rows; i++) frames.push(i);
      this.anims.default = { frames, fps: o.fps || 8, loop: 'loop' };
    }
    for (const k in this.anims) {
      const an = this.anims[k];
      an.frames = an.frames || [];
      an.loop = an.loop || 'loop';
      an.fps = an.fps || 8;
      if (!an.frames.length) {
        for (let i = 0; i < this.cols * this.rows; i++) an.frames.push(i);
      }
    }
    this.current = 'default' in this.anims ? 'default' : Object.keys(this.anims)[0];
    this.idx = 0;
    this.acc = 0;
    this.dir = 1;
    this.done = false;
  }

  play(name, restart = true) {
    if (!this.anims[name]) return;
    if (restart || this.current !== name) { this.idx = 0; this.acc = 0; this.dir = 1; this.done = false; }
    this.current = name;
  }

  stop() { this.done = true; }

  _frameAt(an) {
    return an.frames[this.idx];
  }

  _advance(an, dtMs) {
    if (this.done && an.loop === 'once') return;
    this.acc += dtMs;
    const durs = an.durations;
    const step = () => {
      if (durs && durs.length) return durs[this.idx % durs.length];
      return 1000 / an.fps;
    };
    while (this.acc >= step()) {
      this.acc -= step();
      const n = an.frames.length;
      if (n <= 1) break;
      if (an.loop === 'once') {
        if (this.idx >= n - 1) { this.idx = n - 1; this.done = true; break; }
        this.idx++;
      } else if (an.loop === 'pingpong') {
        this.idx += this.dir;
        if (this.idx >= n) { this.idx = n - 2; this.dir = -1; }
        else if (this.idx < 0) { this.idx = 1; this.dir = 1; }
      } else {
        this.idx = (this.idx + 1) % n;
      }
    }
  }

  update(dtMs) {
    this._advance(this.anims[this.current], dtMs);
  }

  draw(ctx, x, y, opts = {}) {
    const an = this.anims[this.current];
    const f = this._frameAt(an);
    const sx = (f % this.cols) * this.frameW;
    const sy = Math.floor(f / this.cols) * this.frameH;
    const S = this.scale;
    const dw = this.frameW * S, dh = this.frameH * S;
    const px = Math.round(x * S), py = Math.round(y * S);
    ctx.save();
    ctx.imageSmoothingEnabled = false;
    if (opts.alpha != null) ctx.globalAlpha = opts.alpha;
    ctx.translate(px, py);
    if (opts.flip) ctx.scale(-1, 1);
    const dx = -Math.floor(dw / 2);
    const dy = this.anchor === 'center' ? -Math.floor(dh / 2) : -dh;
    ctx.drawImage(this.sheet, sx, sy, this.frameW, this.frameH, dx, dy, dw, dh);
    ctx.restore();
  }

  /* Atajo: dibuja en coordenadas de pantalla (px de dispositivo), no de arte. */
  drawScreen(ctx, px, py, opts = {}) {
    this.draw(ctx, px / this.scale, py / this.scale, opts);
  }
}

class SpriteStack {
  constructor(o) {
    this.sheet = o.sheet;
    this.slices = o.slices;
    const imgW = o.sheet.naturalWidth || o.sheet.width;
    const imgH = o.sheet.naturalHeight || o.sheet.height;
    this.sliceW = o.sliceW || Math.floor(imgW / o.slices);
    this.sliceH = o.sliceH || imgH;
    this.squash = o.squash != null ? o.squash : 0.75;
    this.spacing = o.spacing != null ? o.spacing : 1;
    this.scale = o.scale || 4;
    this.outline = o.outline === undefined ? '#121218' : o.outline;
    this._initBuffer(imgW, imgH);
  }

  _parseColor32(hex) {
    if (!hex) return 0;
    const s = hex.replace('#', '');
    const u8 = new Uint8ClampedArray([
      parseInt(s.slice(0, 2), 16),
      parseInt(s.slice(2, 4), 16),
      parseInt(s.slice(4, 6), 16),
      255,
    ]);
    return new Uint32Array(u8.buffer)[0];
  }

  _initBuffer(imgW, imgH) {
    const tmp = document.createElement('canvas');
    tmp.width = imgW; tmp.height = imgH;
    const tctx = tmp.getContext('2d', { willReadFrequently: true });
    tctx.drawImage(this.sheet, 0, 0);
    this._sheetW = imgW;
    this._src32 = new Uint32Array(tctx.getImageData(0, 0, imgW, imgH).data.buffer);

    const diag = Math.ceil(Math.hypot(this.sliceW, this.sliceH));
    const liftMax = Math.ceil(this.slices * this.spacing);
    const padBot = Math.ceil(diag * this.squash * 0.55) + 6;
    this.bufW = diag + 8;
    this.bufH = Math.ceil(diag * this.squash * 0.55) + liftMax + padBot + 4;
    this.groundX = Math.floor(this.bufW / 2);
    this.groundY = this.bufH - padBot;

    this.canvas = document.createElement('canvas');
    this.canvas.width = this.bufW;
    this.canvas.height = this.bufH;
    this._bctx = this.canvas.getContext('2d');
    this._imgData = this._bctx.createImageData(this.bufW, this.bufH);
    this._out32 = new Uint32Array(this._imgData.data.buffer);
    this._mask = new Uint8Array(this.bufW * this.bufH);
    this._outline32 = this._parseColor32(this.outline);
    this._lastKey = null;
  }

  /* Rasteriza el stack en su buffer low-res (inverse-mapped nearest, cero pinholes,
   * alpha binario + outline exterior 1px opcional). Devuelve this.canvas. */
  renderCanvas(turn = 0) {
    const qTurn = Math.round(turn * 512);
    const key = `${qTurn}|${this.squash}|${this.spacing}|${this.outline}`;
    if (key === this._lastKey) return this.canvas;
    this._lastKey = key;

    const bw = this.bufW, bh = this.bufH;
    const out = this._out32, mask = this._mask, src = this._src32;
    out.fill(0);
    mask.fill(0);

    const sw = this.sliceW, sh = this.sliceH, sheetW = this._sheetW;
    const hw = sw * 0.5, hh = sh * 0.5;
    const cos = Math.cos(-turn), sin = Math.sin(-turn);
    const ac = Math.abs(cos), as = Math.abs(sin);
    const rX = Math.ceil(ac * hw + as * hh) + 1;
    const rY = Math.ceil((as * hw + ac * hh) * this.squash) + 1;
    const invSq = 1 / this.squash;
    const gx = this.groundX, gy = this.groundY;

    for (let z = 0; z < this.slices; z++) {
      const cy = gy - Math.round(z * this.spacing);
      const y0 = Math.max(1, cy - rY), y1 = Math.min(bh - 2, cy + rY);
      const x0 = Math.max(1, gx - rX), x1 = Math.min(bw - 2, gx + rX);
      const zOff = z * sw;
      for (let py = y0; py <= y1; py++) {
        const dy = (py - cy) * invSq;
        const rowOff = py * bw;
        for (let px = x0; px <= x1; px++) {
          const dx = px - gx;
          const sx = Math.floor(dx * cos - dy * sin + hw);
          const sy = Math.floor(dx * sin + dy * cos + hh);
          if (sx >= 0 && sx < sw && sy >= 0 && sy < sh) {
            const c = src[sy * sheetW + zOff + sx];
            if ((c >>> 24) >= 128) {
              out[rowOff + px] = c | 0xff000000;
              mask[rowOff + px] = 1;
            }
          }
        }
      }
    }

    if (this._outline32) {
      const oc = this._outline32;
      for (let y = 1; y < bh - 1; y++) {
        const r = y * bw;
        for (let x = 1; x < bw - 1; x++) {
          const i = r + x;
          if (!mask[i] && (mask[i - 1] | mask[i + 1] | mask[i - bw] | mask[i + bw])) {
            out[i] = oc;
          }
        }
      }
    }

    this._bctx.putImageData(this._imgData, 0, 0);
    return this.canvas;
  }

  /* x,y = punto donde el objeto toca el suelo (px de arte). turn en radianes. */
  draw(ctx, x, y, opts = {}) {
    const cv = this.renderCanvas(opts.turn || 0);
    const S = this.scale;
    ctx.save();
    ctx.imageSmoothingEnabled = false;
    const dx = Math.round((x - this.groundX) * S);
    const dy = Math.round((y - this.groundY) * S);
    ctx.drawImage(cv, 0, 0, this.bufW, this.bufH, dx, dy, this.bufW * S, this.bufH * S);
    ctx.restore();
  }
}

/* Carga un directorio producido por pixelize.py (manifest.json + sheet.png). */
async function loadSprite(dirUrl) {
  const base = dirUrl.endsWith('/') ? dirUrl : dirUrl + '/';
  const [manifest, img] = await Promise.all([
    fetch(base + 'manifest.json').then(r => r.json()),
    new Promise((res, rej) => {
      const i = new Image();
      i.onload = () => res(i);
      i.onerror = rej;
      i.src = base + 'sheet.png';
    }),
  ]);
  const spr = new PixelSprite({
    sheet: img,
    frameW: manifest.frame_w, frameH: manifest.frame_h,
    cols: manifest.cols, rows: manifest.rows,
    scale: manifest.scale || 4,
    anchor: manifest.anchor || 'bottom-center',
    animations: manifest.animations || undefined,
    fps: manifest.fps_default || 8,
  });
  return { sprite: spr, manifest };
}
