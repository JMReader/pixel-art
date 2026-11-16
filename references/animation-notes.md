# Notas de animación para pixel art

Destilado de guías clásicas y threads de Reddit/X sobre animar sprites de pixel art,
más lecciones de pipelines reales con Nano Banana / GPT-Image. Usar para decidir
cantidad de frames, timing y qué pedirle al generador.

## Walk cycle — las 4 key poses

1. **Contact** — pie delantero toca el suelo, pie trasero empuja. Postura más abierta.
2. **Down / passing** — peso sobre la pierna de apoyo, cuerpo en su punto MÁS BAJO.
3. **Contact** (otro lado) — espejo de la 1.
4. **Up / passing** — cuerpo en su punto MÁS ALTO, piernas juntas.

El frame "passing" es el que todos olvidan: sin él el walk parece deslizarse.
Reglas: el cuerpo sube y baja ~1px por paso; brazos oscilan opuestos a las piernas;
el pie que carga peso NO se mueve (nada de foot sliding); el cuerpo entero se mueve
(no solo las extremidades — si no, parece clavado).

Frames: 4 (mínimo viable: contact+pass por lado) a 8 (más fluido). Chibi/stubby: 2-4.
Una walk de 8 frames captura contact, down, pass, up + inbetweens.

## Idle

- 2-4 frames, loop lento. El más común: rebote de respiración de 1px.
- Truco de personalidad: el pelo/capa/s Ombro se mueve con 1 frame de delay
  (follow-through) — da sensación de peso y vida sin costo.
- En 16×16 el idle puede ser literalmente 2 frames (el mismo walk cycle a 2 frames
  que los JRPG 8-bit usaban, gracioso pero válido).

## Cantidad de frames por estilo

| Estilo | Walk | Run | Idle | Attack |
|---|---|---|---|---|
| Chibi / muy chico | 2-4 | 4-6 | 2 | 2-3 |
| Normal (32px) | 6-8 | 6-8 | 2-4 | 3-6 |
| Detallado (64px+) | 8-12 | 8-12 | 4 | 6-8 |

## Timing (ms por frame — no uniforme)

| Acción | Frames | ms/frame aprox |
|---|---|---|
| Idle respiración | 2-4 | 300-500 |
| Walk | 4-6 | 100-150 (contact más largo) |
| Run | 6-8 | 60-100 |
| Attack wind-up | 1-2 | 60-80 (rápido) |
| Attack impacto | 1-2 | 120-200 (retenido) |
| Salto despegue | 1-2 | 60-80 |
| Apex del salto | 1 | 120-180 (retenido) |
| Landing squash | 1-2 | 80-120 |

El timing uniforme = metrónomo mecánico. En `manifest.json` → `durations_ms`
(o `animations.<nombre>.durations` en el HTML) se expressa por frame.
En `pixel-sprite.js` las `durations` pisan al `fps`.

## Principios que sobreviven a 16px

- **Squash & stretch**: 1-3px de deformación. Cuerpo baja 1px en contact,
  estira sutil al saltar, aplasta al aterrizar.
- **Anticipación**: 1 frame de crouch antes de saltar/atacar. Sin eso todo flota.
- **Follow-through / overlap**: pelo, capa, arma siguen moviéndose un frame
  después del cuerpo; no todo arranca y frena junto.
- **Arcos**: manos y pies viajan en curva, nunca en línea recta.
- **Easing por spacing**: poses juntas = lento; lejos = rápido. No hay easing
  frame a frame — el espaciado ES el easing.

## Lecciones de pipelines IA (Reddit/DEV/profesionales)

- **Un sheet por animación** (N frames en grilla estricta) > frames sueltos:
  comparten luz, paleta y generación. Pedir "what moves and what stays still"
  por frame en el prompt.
- **Fondo chroma**: `#FF00FF` magenta o `#00FF00` verde puro + **borde blanco
  de 2-3px** alrededor del sujeto → recorte limpio. Pedir "no grid lines, no
  cell borders" no siempre alcanza: los modelos dibujan paneles igual →
  `pixelize.py --auto` corta por gutters o se regenera.
- **Post-proceso programático > prompt tuning**: snap a paleta, alpha 0/255,
  registro de frames (alinear siluetas al frame de referencia), un solo factor
  de escala para todo el set. Un frame que deriva 1px se lee como roto en motion.
- **Consistencia**: en Gemini web, derivar todas las acciones en el MISMO chat;
  adjuntar el frame aprobado como referencia en cada generación nueva
  (referenciar el frame 1, nunca encadenar frame N-1 → N).
- **Nano Banana (Gemini)**: excelente en idle/walk simples, gacha diaria gratis
  limitada; sufre con combos complejos. **GPT-Image**: bueno pero tiende a
  interpolar/blur — pedir "stepped motion, no motion blur, hold frames on key
  poses".
- **Resolución**: pedir "each frame 32×32px" en el prompt ayuda, pero la imagen
  real sale a 1024² — el tamaño final lo fija `pixelize.py --size`.
- Alternativa si la IA falla: generar arte limpio y pasará por
  pixelartvillage.com o similar para la conversión a pixel art.

## Sprite stacking (del artículo base)

Para objetos top-down que rotan (autos, props): no es animación de frames sino
**rotación de slices**. Sheet = fila de slices (suelo→techo), se dibujan
espaciados 1px, todos rotados el mismo ángulo, squash vertical ~0.75.
`turn = atan2(vy, vx) - PI/2` para objetos que siguen su velocidad.
Vistas necesarias: top/side/front/back ortográficas → `views_to_slices.py`.
Pitfalls: outline negrita + fills planos (el soft art se corre al rotar),
posición en píxeles enteros, ordenar stacks por punto de suelo (nunca slice a
slice), pre-renderizar stacks estáticos.

## Fuentes

- spritecook.ai/blog/sprite-stacking-pixel-art — stacking + slicing (código probado)
- slynyrd.com Pixelblog 8 (intro animación), Pixelblog 60 (run'n'gun side view)
- finalbossblues.com walk-cycles-part-2 — 3-frame walk, lift-plant-push
- sandromaglione.com pixel-art-character-animations-guide — idle con delay de pelo
- pixeli.pebbly.space knowledge/rules/05-animation — timing table, key poses
- sprite-ai.art/guides/animation-principles — 12 principios adaptados
- reasons.games/img/sprites/agent-prompt.txt — prompt de sheet 8 frames + post-proceso
- akilima.tech/skills/layer-pixel-art — frame-a-frame referenciando frame 1
- roboticape.com — nano banana pro: chroma key + borde blanco, slicing content-aware
- dev.to/kenjidev9662 — workflow nano banana 2 → Unity
- ainycity.com — consistencia de personaje en nano banana (poses + revisiones)
- domer.io/blog/ai-pixel-art-animation-style-consistency-workflow — verbos no adjetivos
- aispritesheet.com/blog/ai-sprite-sheet-generator-for-pixel-art-games — silueta/paleta/escala
- fulifuli.tumblr.com — walk cycle 4 keyframes (contact/down/passing/up)
