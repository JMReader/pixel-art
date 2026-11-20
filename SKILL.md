---
name: pixel-art
description: Genera pixel art animable — sprites, sheets de animación y objetos pseudo-3D (sprite stacking) — con Gemini o ChatGPT vía API o navegador ("argentinian connect" con Playwright), y lo deja listo para animar en HTML/canvas.
argument-hint: "<qué crear> [--ref imagen] [animaciones]"
allowed-tools:
  - read
  - write
  - edit
  - grep
  - glob
  - exec
triggers:
  - user
  - model
---

# pixel-art

Convertí referencias (descripciones, imágenes, prompts) en **pixel art usable y
animable en HTML**. La imagen la genera Gemini o ChatGPT — por API o por el
"argentinian connect" (Playwright manejando la web con tu sesión) — y el pixel
art final lo produce `tools/pixelize.py` (grilla, paleta única, alpha binario,
anchor bottom-center). Para objetos top-down que rotan a cualquier ángulo está
el pipeline de **sprite stacking** del artículo base.

Directorio de la skill: `.devin/skills/pixel-art/` (tools/, assets/, references/).
Todos los paths de abajo son relativos a ese directorio salvo que se indique.

## 0. Setup — solo la primera vez

Si no existe `~/.pixel-art/config.json`, ANTES de generar nada preguntá con
`ask_user_question` cómo quiere generar el usuario:

| Opción | Qué configura |
|---|---|
| **API — Gemini** | `backend:"api"`, `provider:"gemini"`, `model:"gemini-3-pro-image"`. Key: env `GEMINI_API_KEY` o pegada (se guarda en el config, chmod 600) |
| **API — OpenAI** | `backend:"api"`, `provider:"openai"`, `model:"gpt-image-1"`. Key: env `OPENAI_API_KEY` o pegada |
| **Argentinian connect — Gemini web** | `backend:"browser"`, `provider:"gemini"`. Tu sesión de gemini.google.com (nano banana) — `gen_native.py` con JS inyectado |
| **Argentinian connect — ChatGPT web** | `backend:"browser"`, `provider:"chatgpt"`. Tu sesión de chatgpt.com — `gen_native.py` |

Preguntar también el modelo si elige API (default sugerido arriba; nano banana
original = `gemini-2.5-flash-image`). Guardar:

```json
{
  "backend": "api|browser",
  "provider": "gemini|openai|chatgpt",
  "model": "...",
  "api_key": "..." // solo si el usuario la pegó; si usó env var, omitir
}
```

`chmod 600 ~/.pixel-art/config.json`. Para browser mode verificar deps:
`python3 -c "import playwright"` y si falla `python3 -m pip install playwright`
(Chrome de sistema alcanza; si no hay, `python3 -m playwright install chromium`).

Si el config ya existe, usarlo. Si el usuario pide explícitamente otro backend
("usá la API aunque esté en browser"), obedecer y actualizar el config.

## 1. Entender el pedido

Extraer del pedido del usuario:

- **Sujeto**: personaje / prop / objeto / efecto. ¿Referencias? (rutas de imagen
  locales → adjuntar con `--image`; si no hay, trabajar desde descripción).
- **Animaciones necesarias**: idle, walk, run, jump, attack, death, custom.
  Si no las dice, proponer las mínimas (idle + walk) y confirmar.
- **Vista**: side (plataformas), top-down, 3/4, o **stacking** si es un objeto
  que debe rotar a cualquier ángulo (autos, props, buildings).
- **Tamaño objetivo**: default 32×32 por frame; chibi 16, detallado 48-64.
- **Destino**: ¿HTML nuevo, integrar en un HTML existente del proyecto, o solo
  los assets?

## 2. Generar la imagen cruda

Leer `references/prompts.md` y armar el prompt con el bloque de estilo + el
template que aplique (sheet único multi-frame, frame-a-frame, 4 vistas, o
desde referencia). Reglas:

- **Una animación = un sheet** (≤8 frames). Para más frames o acciones complejas,
  usar el modo frame-a-frame referenciando el frame 1 aprobado.
- Fondo chroma `#FF00FF` o `#00FF00` + borde blanco 2-3px si es personaje.
- Especificar la animación frame por frame (qué se mueve y qué NO).
- Guardar raws en `<proyecto>/assets/pixel-art/<nombre>/raw/`.

Comandos según config:

```bash
# API Gemini
python3 .devin/skills/pixel-art/tools/gen_gemini.py --prompt-file prompt.txt \
    --image ref.png --out assets/pixel-art/héroe/raw/sheet.png --aspect 1:1

# API OpenAI
python3 .devin/skills/pixel-art/tools/gen_openai.py --prompt "..." \
    --image ref.png --out assets/pixel-art/héroe/raw/sheet.png

# Argentinian connect (Gemini web / ChatGPT web con tu sesión)
python3 .devin/skills/pixel-art/tools/gen_native.py --provider chatgpt \
    --prompt-file prompt.txt --image ref.png --out assets/pixel-art/héroe/raw/sheet.png
# --same-chat: retoma el último chat del provider (URLs en
# ~/.pixel-art/chats.json) — usarlo SIEMPRE al iterar un mismo sujeto:
# "keep this, fix that" conserva identidad/paleta sin re-describir.
# El adjunto se prueba por 4 vías (paste→drop→input file→Cmd+V real) y
# aborta si no se confirma: nunca genera sin la referencia.
# gen_native.py = Playwright solo lanza tu Chrome logueado; TODA la
# interacción es page.evaluate (paste del prompt + adjunto File por
# DataTransfer + send por JS + imagen por fetch→base64). Nada de clicks/
# locators: no existe "element detached" ni "disabled" ni falso positivo
# de imagen vieja (Set de srcs + md5 contra raws previos).
# gen_browser.py = el intento anterior con clicks/locators; queda como
# fallback pero falla contra UIs vivas.
```

## 3. Inspeccionar ANTES de procesar

Abrir la imagen generada con `read` (se ve visualmente). Verificar:

- ¿La grilla/celdas son correctas? Contar cols×rows y PASARLOS a pixelize
  (`--cols N --rows M`). Si no hay gutters claros usar `--auto` como tentativa.
- ¿El sujeto es consistente entre frames? Si un frame derivó → regenerar ESE
  frame (frame-a-frame con el frame 1 de referencia), no todo el sheet.
- ¿Fondo limpio? Si hay grid lines/paneles/texto → regenerar con el prompt
  reforzado o recortar a mano.
- ¿Arte lo suficientemente bold/chunk? Si es suave/degradado → pedir
  regeneración con "bold 1px outline, flat fills" o aceptar y cuantizar igual.

## 4. Pixelizar

```bash
python3 .devin/skills/pixel-art/tools/pixelize.py \
    assets/pixel-art/héroe/raw/sheet.png \
    assets/pixel-art/héroe \
    --cols 4 --rows 2 --size 32 --colors 16 --key auto --name héroe
```

Salida: `sheet.png` + `frames/frame_XX.png` + `manifest.json` en el dir del
personaje. Verificar el resultado abriéndolo con `read` — debe verse pixel art
nítido, silueta consistente, alpha limpio. Iterar `--size`, `--colors`,
`--key/--key-thresh`, `--anchor` según lo que se vea.

## 5. Animación — investigación e integración

- Leer `references/animation-notes.md`: key poses (contact/down/pass/up),
  timing por frame, squash & stretch, follow-through.
- Si el movimiento pedido no está cubierto o se quiere inspiración extra:
  `web_search` en Reddit (r/pixelart, r/gamedev, r/sprites) y X sobre
  "{motion} pixel art animation" / "walk cycle pixel art frames"; destilar
  3-6 frames clave y aplicarlos al sheet (regenerando frames si hace falta).
- Definir las animaciones en `manifest.json` → `animations`:
  `{ "idle": {"frames":[0,1],"fps":2,"loop":"loop"},
     "walk": {"frames":[2,3,4,5],"durations":[120,120,120,120],"loop":"loop"} }`
  y ajustar `fps_default`. `durations` (ms por frame) > `fps` — el timing
  no uniforme es lo que da vida.

## 6. Sprite stacking (solo objetos que rotan)

**Cuándo 2D y cuándo 3D** — regla práctica validada con el zorro samurái:

| | 2D sprite (sheet) | Sprite stacking (slices) |
|---|---|---|
| Sirve para | Personajes y TODO lo que anima (walk, jump, attack) | Objetos que ROTAN: vehículos, cofres, barriles, árboles, props |
| Fuerte | Pose, timing, expresión | 360° suave desde solo 4 vistas, un asset cubre todos los ángulos |
| Débil | Solo los ángulos dibujados | Orgánicos: vistas que no coinciden en altura → bandas y ruido voxel |

- Si el objeto **anima** → 2D. Si el objeto **rota** → stacking.
- Personajes SIEMPRE 2D — el stacking los vuelve estatuas de vóxel con
  bandas horizontales (verificado: el turnaround del zorro quedó como
  tótem ruidoso; las IA dibujan vistas lindas pero inconsistentes).
- Única excepción aceptable: efecto ornamental tipo "estatua voxel"
  como curiosidad, nunca como personaje jugable.

Si el pedido es un prop/objeto que gira 360° (auto, zapatilla, caja, edificio):

1. **Un solo comando end-to-end (`tools/photo_to_stack.py`)**:
   ```bash
   python3 .devin/skills/pixel-art/tools/photo_to_stack.py \
       --image ref.jpg --desc "high-top sneaker green black white" \
       --size 52 --out-dir assets/pixel-art/zapa
   ```
   Genera el sheet 2×2 ortográfico (`turnaround.png`), hace chroma-key + despill
   de magenta (`--key auto`), baja las vistas a resolución pixel-art nativa
   (`--size 52`, autos `--size 43` → **14-35 slices** limpios, pelando el
   outline grueso de IA antes del carve para que nunca quede negro moteado
   adentro), y escribe `slices.png` + `meta.json`.
2. **Manual paso a paso** (si ya tenés `vistas.png`):
   ```bash
   python3 tools/views_to_slices.py vistas.png slices.png \
       --key auto --size 52 --shade 0.22 --top-nose down --fill --meta meta.json
   ```
   - El auto-detect asume `top` = más alta, `side` = más ancha mirando a la
     izquierda, `front` y `back` en orden. Pasar `--order "top,side,front,back"`
     si cambia el orden.
3. **Render pixel-perfect (`SpriteStack` en `assets/pixel-sprite.js`)**:
   - Rasteriza en un buffer low-res propio (`spacing = 1` px de arte por slice,
     `squash = 0.72-0.75`, inverse-mapped nearest = **cero huecos entre capas y
     cero pinholes**) y aplica **outline exterior 1px** sobre la silueta ya
     apilada (`outline: '#121218'`).
   - En Canvas 2D: `stack.draw(ctx, x, y, { turn })`.
   - En Three.js / WebGPU: `stack.renderCanvas(turn)` alimenta una
     `THREE.CanvasTexture` con `NearestFilter` (1 draw call por objeto).

## 7. Integrar en HTML

- Copiar `assets/pixel-sprite.js` del proyecto (junto a los assets o en `js/`).
- Si el usuario tiene un HTML destino, integrarlo ahí (respetar su estructura);
  si no, crear `index.html` demo en la carpeta del asset o del proyecto:
  canvas + `loadSprite('assets/pixel-art/<nombre>/')` o `new PixelSprite(...)`
  con el sheet cargado, `sprite.play('walk')`, `update(dt)` + `draw(ctx,x,y,{flip})`
  en el game loop, `image-rendering: pixelated` en el canvas por las dudas.
- Movimiento sugerido del demo: caminar con ←/→ (flip por dirección), idle
  cuando está quieto, jump con Space (anim 'jump' + squash CSS/canvas si existe).
- Verificar abriendo la página (browser_preview si hay server, o pedir al
  usuario que la abra). El sprite debe verse nítido y animarse.

## Reglas duras

- NUNCA saltarse la inspección visual de la imagen generada (paso 3).
- Una paleta por sheet — la unifica pixelize, no el prompt.
- Frames nunca se estiran: `fit_frame` preserva aspecto con NEAREST.
- Anchor bottom-center para personajes (los pies no flotan al animar).
- Alpha siempre binario (0/255) — el semi-transparente rompe el pixel art.
- Si la generación falla 2 veces seguidas con el mismo backend, ofrecer
  cambiar de provider (API ↔ browser) o ajustar el prompt.
- No commitear `raw/` ni configs con keys sin avisar; `~/.pixel-art/` queda
  fuera del repo.

## Estructura de salida estándar

```
<proyecto>/
  assets/pixel-art/<nombre>/
    raw/            # imágenes tal como salieron del generador
    sheet.png       # sprite sheet procesado
    frames/         # frames individuales
    manifest.json   # cols, rows, frame_w/h, animations, fps_default
    slices.png      # (solo stacking) fila de slices
  index.html        # demo animada (o integración en HTML existente)
  js/pixel-sprite.js
```
