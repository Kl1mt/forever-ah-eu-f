/// <reference types="node" />
// Spec 09 section 2a: a colour is written in index.css only (and built from the tokens in
// lib/theme.ts). No hex, rgb( or hsl( literal and no fixed Tailwind palette colour in a
// component, a page or a chart option: they use the tokens (`text-pos`, `tok('pos')`).
import { readdirSync, readFileSync } from 'node:fs'
import { join, relative } from 'node:path'
import { describe, expect, it } from 'vitest'

const SRC = join(__dirname, '..')
const ALLOWED = new Set(['lib/theme.ts'])
const LITERAL = /#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b|\b(?:rgba?|hsla?|oklch|oklab)\(/
const PALETTE =
  /\b(?:text|bg|border|ring|fill|stroke|from|via|to|outline|decoration|shadow|divide|accent|caret)-(?:white|black|(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-\d{2,3})\b/

function files(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = join(dir, e.name)
    if (e.isDirectory()) return files(p)
    return /\.tsx?$/.test(e.name) && !/\.test\.tsx?$/.test(e.name) ? [p] : []
  })
}

/** The lines of `code` that write a colour. */
export function hardColours(code: string): string[] {
  return code.split('\n').filter((line) => LITERAL.test(line) || PALETTE.test(line))
}

describe('colours come from the tokens', () => {
  it('finds literals and palette classes', () => {
    expect(hardColours("color: '#f2c94c'")).toHaveLength(1)
    expect(hardColours("color: 'rgba(63,185,80,0.10)'")).toHaveLength(1)
    expect(hardColours('className="bg-black/60 p-4"')).toHaveLength(1)
    expect(hardColours('className="text-red-500"')).toHaveLength(1)
    expect(hardColours("color: tok('pos', 0.1)")).toHaveLength(0)
    expect(hardColours('to="/help/glossary#estimated" className="text-pos bg-surface-2"')).toHaveLength(0)
  })

  it('no source file writes a colour', () => {
    const found = files(SRC)
      .filter((f) => !ALLOWED.has(relative(SRC, f)))
      .flatMap((f) => hardColours(readFileSync(f, 'utf8')).map((line) => `${relative(SRC, f)}: ${line.trim()}`))
    expect(found).toEqual([])
  })
})
