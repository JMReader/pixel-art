# pixel-art

Skill de agente (Devin CLI / cualquier agente que lea `SKILL.md`) que genera
**pixel art animable** con IA y lo deja listo para animar en HTML/canvas:

- Sprites y sheets de animación (idle, walk, jump, attack...)
- Objetos pseudo-3D por *sprite stacking* (4 vistas → slices)
- Procesamiento: chroma-key, paleta unificada, alpha binario, grilla fija
- Runtime JS incluido: `PixelSprite` (animación) + `SpriteStack` (rotación)

## Demos en vivo (todo hecho con este repo)

| Demo | Qué muestra | Link |
|---|---|---|
| 🦔 La Taleñita | Erizo animado caminando por valle→quebrada con historia interactiva | [talenita-site.vercel.app](https://talenita-site.vercel.app) |
| 🎏 Koi loader | Dos koi nadando en círculo — loader listo para cualquier app | [koi-loader-site.vercel.app](https://koi-loader-site.vercel.app) |
| 🌊 Demo day | Océano ASCII + kois que saltan la pantalla entre slides | [manija.vercel.app](https://manija.vercel.app) |

Sprites reales generados por el pipeline:

| Erizo (4×2, idle/walk/wave) | Koi (8 frames, swim/leap) |
|---|---|
| ![](docs/img/erizo-sheet.png) | ![](docs/img/koi-sheet.png) |

| Fondo procedural | Zorro samurái (sheet) |
|---|---|
| ![](docs/img/pano-valle.png) | ![](docs/img/zorro-sheet.png) |

Sprite stacking pseudo-3D desde una foto (`photo_to_stack.py` → 33 slices de 20×52 px girando en 360°):

![](docs/img/j1-stack-angles.png)

## Instalación

Copiar esta carpeta como skill:

```bash
cp -r pixel-art <tu-proyecto>/.devin/skills/pixel-art
```

(o el directorio de skills que use tu agente: `.agents/skills/`, etc.)

## Backends de generación

El skill pregunta en la primera ejecución y guarda la elección en
`~/.pixel-art/config.json`:

| Backend | Herramienta | Qué necesita |
|---|---|---|
| Gemini API | `tools/gen_gemini.py` | `GEMINI_API_KEY` (o `--key`) |
| OpenAI API | `tools/gen_openai.py` | `OPENAI_API_KEY` (o `--key`) |
| **Argentinian connect** | `tools/gen_native.py` | Tu Chrome logueado en ChatGPT/Gemini — sin API key |

`gen_native.py` usa Playwright solo para lanzar tu Chrome con perfil
persistente (`~/.pixel-art/browser-profile`); toda la interacción es
JavaScript inyectado (paste del prompt, adjunto por DataTransfer, imagen
extraída con fetch→base64). `gen_browser.py` queda como fallback legacy.

## Pipeline típico

```bash
# A) Personaje / sprite 2D animable:
python3 tools/gen_native.py --prompt-file prompt.txt --image ref.png --out raw.png
python3 tools/pixelize.py raw.png out/ --cols 4 --rows 2 --size 32
# → animar en HTML con assets/pixel-sprite.js (PixelSprite)

# B) Objeto / zapatilla / vehículo pseudo-3D (foto o prompt → 360° sprite stack):
python3 tools/photo_to_stack.py --image foto.jpg \
  --desc "high-top sneaker green black white" --size 52 --out-dir out/zapa
# → turnaround.png + slices.png + meta.json listos para SpriteStack (Canvas 2D o Three.js/WebGPU)
```

## Regla de oro

- **Anima** → sprite sheet 2D (personajes siempre acá).
- **Rota** → sprite stacking (vehículos, cofres, props — no orgánicos).

Más detalle en `SKILL.md` y `references/`.
