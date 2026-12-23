# Logo

An hourglass that is also a gavel, and whose glass is one infinity line: time ("Forever"),
the auction house, and selling at the right moment. Made at the user's request on
2026-12-23, after a first version with gradients and a violet tile that looked
machine-made. Four flat colours, no gradients or glow: green `#1d4a42`, gold `#e2a336`,
paper `#efe3c6`, copper `#bf6f3c`. The sand lies level although the glass is tilted.
Every shape is drawn for this project; nothing is taken from the game (no logo, crest,
icon or font of Blizzard's), which CurseForge requires of a project's logo.

| File | Use |
|---|---|
| `curseforge-400.png` | **CurseForge project logo**: 400 x 400, full square, no transparency |
| `logo.svg` | the logo on its rounded tile, 48 px and larger (login page) |
| `logo-square.svg` | the same on a full square, for places that round the corners themselves |
| `logo-small.svg` | simplified, 20 to 48 px: thicker line and frame (favicon, sidebar) |
| `logo-tiny.svg` | 16 px: the infinity glass in its frame, level, without handle and sand |
| `mark.svg`, `mark-512.png` | without a tile, transparent background |

The SVG files are the source. After changing one, export the PNG files and the copies in
`frontend/public/` (`favicon.svg`, `favicon.ico`, `apple-touch-icon.png`, `logo.svg`):

```bash
node docs/brand/render.cjs
```

Then raise the number in `/favicon.svg?v=2` and `/favicon.ico?v=2` in
`frontend/index.html`. Browsers remember a tab icon by its address and keep showing the
old one until the page is reloaded.

The colours in these files are fixed on purpose: a logo does not follow the theme tokens
of `frontend/src/index.css`.
