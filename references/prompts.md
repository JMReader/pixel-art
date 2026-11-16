# Biblioteca de prompts para pixel art con IA

Destilado de pipelines reales (reasons.games, akilima, roboticape, dev.to/nano-banana,
spritecook.ai). Regla de oro: **la imagen generada es materia prima; el pixel art final
lo define `pixelize.py`**. Pedí arte limpio y chunk, no "pixel perfect" — los modelos
 rara vez respetan la grilla de verdad.

## Bloque de estilo base (va en casi todos los prompts)

```
16-bit pixel art style, chunky visible pixels, flat 2-3 tone shading,
crisp hard edges, NO anti-aliasing, NO gradients, NO soft shadows,
bold 1px dark outline around the subject, limited palette, no text, no labels.
```

Para fondos: `solid flat #FF00FF magenta background` (chroma key) o
`solid flat #00FF00 pure green background, RGB(0,255,0), no gradients, no noise`.
Truco que funciona muy bien (roboticape): pedir **borde blanco de 2-3px alrededor de
cada sprite** — separa el sujeto del fondo y simplifica el recorte.

## 1. Sheet de animación en una sola generación (preferido para ≤8 frames)

Un solo sheet comparte generación, luz y paleta — nunca pidas un frame por vez
para una misma animación.

```
{STYLE BLOCK}
Sprite sheet of {descripción del personaje/objeto}, {vista} view.
Exactly {N} distinct frames in a strict {cols}x{rows} grid, equal cells,
left to right then top to bottom. The character stays at the SAME position,
size and palette in every cell.
Palette: {lista hex, ~12-16 colores}.
Background: solid flat #FF00FF magenta in every cell, fully opaque, no grid
lines, no cell borders, no panels.
Motion — {nombre de la animación}: {descripción frame por frame:
"frame 1 ...; frame 2 ..."} naming what moves AND what must stay still
("the body stays planted; only the legs swing").
Each frame {WxH}px, small in-game sprite, not an illustration.
```

Para loops: `equally alive in all N frames`. Para one-shots:
`progresses to a peak and settles`.

Ejemplo de motion bien especificado (walk 4 frames):
`frame 1 contact left foot forward arms opposite; frame 2 body lowest passing
pose; frame 3 contact right foot (mirror of 1); frame 4 passing pose, body highest`.

## 2. Frames uno por uno (para >8 frames o acciones complejas)

Los modelos deforman el personaje entre celdas de un sheet grande. Alternativa:

1. Generar y aprobar el **frame 1** (idle o contact pose) aislado.
2. Cada frame siguiente se genera **referenciando el frame 1** (no el anterior —
   encadenar acumula drift y en el frame 4 es otro personaje):

```
{STYLE BLOCK} Same character, same palette, same {WxH}px grid, {vista}.
Attached image is the approved frame 1 — keep identity, proportions, colors,
light direction and ground line IDENTICAL.
Change ONLY: {descripción del frame: "left leg forward mid-stride, right arm
swinging back, body 1px lower"}. Everything else stays pixel-identical.
Background: solid flat #FF00FF. Full body visible, feet on the same baseline.
```

3. Revisar el set completo y regenerar los frames que derivaron.

## 3. Cuatro vistas ortográficas (para sprite stacking de props/objetos)

Del artículo base — objetos top-down que rotan a cualquier ángulo:

```
Orthographic model sheet of one {objeto}, {descripción breve de forma/colores},
{dims aprox}. Four views in a 2x2 grid:
Top-left: TOP view looking straight down, object pointing DOWN.
Top-right: SIDE view, object pointing LEFT.
Bottom-left: FRONT view. Bottom-right: BACK view.
Strictly orthographic, no perspective, no tilt, no three-quarter angle.
Same scale in every view so length, width and height match between views.
{STYLE BLOCK} 1px dark outline around each view, flat color fills, no shadows,
no ground, generous empty space between views. Each view about {N}px.
```

Después: `python3 tools/views_to_slices.py vistas.png slices.png --shade 0.25`
y render con `SpriteStack` (ver pixel-sprite.js).

## 4. Desde una referencia (foto, dibujo, otro sprite)

- **API**: pasar la imagen con `--image ref.png` (Gemini: inline_data;
  OpenAI: /v1/images/edits).
- **Browser**: adjuntar el archivo en el chat antes de mandar el prompt.
- Prompt tipo "style DNA": primero pedirle al modelo de texto (o deducirlo
  nosotros) anatomía + paleta de la referencia y volcarla como constraints:

```
{STYLE BLOCK}
Redraw the attached character/reference as a {WxH}px pixel art sprite.
Keep: {rasgos identificables — pelo, colores, outfit, silueta}.
Side view facing right, full body, standing idle pose A.
{vista/grilla/background según corresponda}
```

## 5. Lista de restricciones negativas (reusar siempre)

```
no photorealism, no anti-aliasing, no smooth gradients, no motion blur,
no lens flare, no depth of field, no 3D render, no text artifacts,
no extra limbs, no inconsistent palette, no soft edges, no drop shadows,
no ground plane, no grid lines, no cell borders.
```

## Notas de consistencia entre generaciones

- En Gemini web, seguir el MISMO chat para derivar acciones del mismo personaje:
  la consistencia es altísima y se puede iterar "keep this, fix only that".
- Pedir "same character as the attached/previous image" + adjuntar el frame
  aprobado es más confiable que describir al personaje de nuevo.
- Si el modelo agrega paneles/bordes de celda aunque se los prohíbas:
  `pixelize.py` los recorta por gutters con `--auto`, o se regeneran.
- La paleta final NO depende del prompt: `pixelize.py --colors N` unifica todo
  el sheet a una sola paleta. Igual conviene declarar los hex en el prompt para
  que la imagen fuente ya venga con esa paleta.
