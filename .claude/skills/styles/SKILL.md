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

### Status colors

| Token | On light backgrounds | On `ink` |
|---|---|---|
| `error` | `#B42318` | `#FDA29B` |
| `warning` | `#B54708` | `#FF9C66` |
| `success` | `#067647` | `#6CE9A6` |

All pairs reach at least 4.5:1 on white, `mist` and `ink`. Always add an icon and text, never color alone. Do not use `halo` as the warning color: it belongs to Tha, and a warning in the same gold would look like decoration.

### Web page shades

The web page adds lighter and darker purples for surfaces, borders and secondary text. They are defined once, in `server/web/src/index.css`: use its tokens, such as `bg-card` or `text-muted-foreground`, never a hex value. In the light theme, `warning` is `#A34704` there, because `#B54708` on the darkest surface is only 4.3:1.

### Chart colors

| Token | Light | Dark | Use |
|---|---|---|---|
| `--chart-1` | `#7C3AED` | `#9F67FF` | First or only series |
| `--chart-2` | `#0B7FA3` | `#0E9AB5` | Second series |

Both pairs reach 3:1 on the card background and stay apart for people with color blindness. Error, warning and success are never series colors.

### Not decided yet

The font. Ask the user before choosing one, then add the answer here. Until then the web page uses the system font stack.

## Logo

File: `docs/assets/logo.svg`.

- Two vertical rounded eyes and a small smile in `mist`, on a rounded `amethyst` screen.
- The halo floats above the screen, with a gap and **no background behind it**.
- The area around the logo is transparent, with no outer tile or border.
- The user rejected two earlier versions: a face inside a larger colored tile, and eyes plus halo without the screen.

Export other formats from the SVG instead of redrawing it. After a change, look at it at 112 px and 32 px, on white and on `#0D1117` (GitHub's dark background).

## Tha's face

Every version of Tha has the halo. The only exception is the angry expression, where two horns replace it. The states differ by eyes and movement, not only by color, so they can be told apart at a glance and by people who do not see colors well.

The approved reference for the board is [face-mockup.html](../../../docs/assets/face-mockup.html).

| State | When |
|---|---|
| Idle | Waiting for the wake word |
| Sleeping | No interaction for 2 minutes, or asked to sleep |
| Listening | The user is speaking |
| Thinking | Waiting for the answer |
| Speaking | Tha is answering |
| Error | The model cannot be used, for example because the API key is missing or rejected |
| Disconnected | The board cannot reach the server |

Error and disconnected must look different: they are different problems with different fixes.

## Screens

- **Board**: 320×240, no touch. Tha fills the screen, or sits small at the top left with a dashboard in the rest. The display uses 16-bit color, so check colors on the real board and avoid subtle gradients.
- **Web page**: light and dark theme following the system setting, with no switch. Flat surfaces and plenty of space, with amethyst for the main action only. If everything is purple, nothing stands out. Buttons, inputs and links in the navigation are at least 44 px high.
- The web page is in English. On the board, text follows the language Tha speaks.
- Keep keyboard focus visible, and respect `prefers-reduced-motion` in web animations.
