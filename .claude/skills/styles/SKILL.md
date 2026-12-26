---
name: styles
description: >-
  Colors, logo and look of ThAssistant: the amethyst palette with hex values
  and contrast, the golden halo, Tha's face and its states. Use whenever you
  build or change anything visible, including web page components, CSS or theme
  tokens, LVGL screens and dashboards on the ESP32, the logo, icons, favicons,
  charts, images and mockups, or when the user asks about colors or style.
---

# Colors and style

Tha is a small, friendly face. Purple is the color of the whole system, and the golden halo is Tha's signature.

## Palette

| Token | Hex | Use |
|---|---|---|
| `amethyst` | `#7C3AED` | Main color: logo, Tha's face, primary buttons, active items |
| `lilac` | `#C4B5FD` | Accents and links on dark backgrounds |
| `mist` | `#F5F0FF` | Eyes, smile, text on amethyst, light backgrounds |
| `ink` | `#1E1038` | Dark backgrounds, text on light backgrounds |
| `halo` | `#F0AE00` | The halo |

Define these once per platform (CSS variables on the web, one header in the firmware) and refer to them by name, so a color change is one edit.

### Contrast

Text needs 4.5:1. Icons, borders and large shapes need 3:1.

| Pair | Ratio | Text? |
|---|---|---|
| `mist` on `ink`, `ink` on `mist` | 15.8 | Yes |
| `lilac` on `ink` | 9.6 | Yes |
| `halo` on `ink`, `ink` on `halo` | 9.1 | Yes |
| `mist` on `amethyst`, `amethyst` on `mist` | 5.1 | Yes |
| `amethyst` on `ink` | 3.1 | No, shapes only |
| `halo` on `amethyst` | 2.9 | No, decoration only |
| `halo` on white | 1.9 | No, decoration only |

Gold on white is too weak for text or for an icon that carries meaning.

### Not decided yet

Colors for error, warning and success, the font, and whether the web page has a light theme, a dark theme or both. Ask the user before choosing, then add the answer here. Do not use `halo` as the warning color: it belongs to Tha, and a warning in the same gold would look like decoration.

## Logo

File: `docs/assets/logo.svg`.

- Two vertical rounded eyes and a small smile in `mist`, on a rounded `amethyst` screen.
- The halo floats above the screen, with a gap and **no background behind it**.
- The area around the logo is transparent, with no outer tile or border.
- The user rejected two earlier versions: a face inside a larger colored tile, and eyes plus halo without the screen.

Export other formats from the SVG instead of redrawing it. After a change, look at it at 112 px and 32 px, on white and on `#0D1117` (GitHub's dark background).

## Tha's face

Every version of Tha has the halo. The states differ by eyes and movement, not only by color, so they can be told apart at a glance and by people who do not see colors well.

| State | When |
|---|---|
| Idle | Waiting for the wake word |
| Listening | The user is speaking |
| Thinking | Waiting for the answer |
| Speaking | Tha is answering |
| Error | The model cannot be used, for example because the API key is missing or rejected |
| Disconnected | The board cannot reach the server |

Error and disconnected must look different: they are different problems with different fixes.

## Screens

- **Board**: 320×240, no touch. Tha fills the screen, or sits small at the top left with a dashboard in the rest. The display uses 16-bit color, so check colors on the real board and avoid subtle gradients.
- **Web page**: flat surfaces and plenty of space, with amethyst for the main action only. If everything is purple, nothing stands out.
- Text the user sees is in Italian.
- Keep keyboard focus visible, and respect `prefers-reduced-motion` in web animations.
