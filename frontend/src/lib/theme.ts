// The bridge from the design tokens (index.css) to places CSS cannot reach: the chart
// canvas. Chart options name a token (`tok('pos')`, `tok('pos', 0.1)`) and Chart.tsx
// resolves it to the token's value when the chart is drawn. With index.css this is the
// only file that may build a colour string (lib/no-hard-colours.test.ts).

export type Token =
  | 'bg' | 'surface' | 'surface-2' | 'surface-3' | 'line'
  | 'text' | 'muted' | 'faint'
  | 'accent' | 'accent-ink' | 'accent-soft'
  | 'pos' | 'neg' | 'warn'
  | 'gold' | 'silver' | 'copper'
  | 'buy' | 'sell'
  | 'chart-line' | 'chart-area' | 'chart-grid' | 'chart-axis' | 'chart-sold' | 'chart-listed'

/** A token as a chart colour, optionally at an opacity (0..1). */
export function tok(name: Token, alpha?: number): string {
  return alpha == null ? `var(--${name})` : `var(--${name} / ${alpha})`
}

/** The series colours of a chart with several unnamed series, in order. */
export const CHART_COLORS = [tok('chart-line'), tok('buy'), tok('pos'), tok('sell'), tok('neg'), tok('gold'), tok('chart-listed')]

/** A line's soft area: the colour fading to nothing at the bottom (spec 09 section 2a). */
export function areaFade(name: Token, top = 0.34) {
  return {
    type: 'linear' as const,
    x: 0,
    y: 0,
    x2: 0,
    y2: 1,
    colorStops: [
      { offset: 0, color: tok(name, top) },
      { offset: 1, color: tok(name, 0) },
    ],
  }
}

const TOKEN = /^var\(--([\w-]+)(?: \/ ([\d.]+))?\)$/

/** `#rrggbb`, `#rgb` or `rgb(r g b / a)` as [r, g, b, a]; null for anything else. */
export function parseColor(value: string): [number, number, number, number] | null {
  const v = value.trim()
  let m = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(v)
  if (m) {
    const h = m[1].length === 3 ? [...m[1]].map((c) => c + c).join('') : m[1]
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16), 1]
  }
  m = /^rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)(?:\s*[/,]\s*([\d.]+))?\s*\)$/i.exec(v)
  if (m) return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] == null ? 1 : Number(m[4])]
  return null
}

const cache = new Map<string, string>()
function readVar(name: string): string {
  let v = cache.get(name)
  if (v == null) {
    v = getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim()
    if (v) cache.set(name, v) // dark only: a token never changes while the page is open
  }
  return v
}

/** A `tok()` string as a colour the canvas understands; any other string unchanged. */
export function resolveColor(value: string, read: (name: string) => string = readVar): string {
  const m = TOKEN.exec(value)
  if (!m) return value
  const raw = read(m[1])
  if (m[2] == null) return raw || value
  const c = parseColor(raw)
  return c ? `rgba(${c[0]},${c[1]},${c[2]},${c[3] * Number(m[2])})` : raw || value
}

/** Every `tok()` string in a chart option resolved, at any depth; functions are kept. */
export function resolveTokens<T>(option: T, read?: (name: string) => string): T {
  if (typeof option === 'string') return resolveColor(option, read) as T
  if (Array.isArray(option)) return option.map((x) => resolveTokens(x, read)) as T
  if (option && typeof option === 'object' && Object.getPrototypeOf(option) === Object.prototype) {
    const out: Record<string, unknown> = {}
    for (const [k, v] of Object.entries(option)) out[k] = resolveTokens(v, read)
    return out as T
  }
  return option
}
