# Logo

An auction gavel at the moment it strikes, drawn like a woodcut: two flat colours, ink
`#1c1814` on gold `#e2a336`, with tapered cuts where a rendering would have shading. No
gradients, glow or violet tile (the first version had them; the user found that it looked
machine-made). Every shape is drawn
for this project; nothing is taken from the game (no logo, crest, icon or font of
Blizzard's), which CurseForge requires of a project's logo.

| File | Use |
|---|---|
| `curseforge-400.png` | **CurseForge project logo**: 400 x 400, full square, no transparency |
| `logo.svg` | the logo on its rounded tile, 48 px and larger (login page) |
| `logo-square.svg` | the same on a full square, for places that round the corners themselves |
| `logo-small.svg` | simplified, 20 to 48 px: three thick cuts, no strike marks (favicon, sidebar) |
| `logo-tiny.svg` | 16 px: the silhouette alone, because the cuts blur there |
| `mark.svg`, `mark-512.png` | the gavel in gold without a tile, transparent background |
| `options/*.svg` | five other ideas shown to the user on 2026-12-23; delete them once the choice is final |

The SVG files are the source. After changing one, export the PNG files and the copies in
`frontend/public/` (`favicon.svg`, `favicon.ico`, `apple-touch-icon.png`, `logo.svg`):

```bash
node docs/brand/render.cjs
```

The colours in these files are fixed on purpose: a logo does not follow the theme tokens
of `frontend/src/index.css`.
