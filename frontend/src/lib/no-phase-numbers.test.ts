/// <reference types="node" />
// P12: no phase number ("P16", "P09B") in text a user can see. Every string literal and
// JSX text of the app's source is checked (comments are not: they never render), and
// the Markdown help articles as a whole.
import { readdirSync, readFileSync } from 'node:fs'
import { join, relative } from 'node:path'
import ts from 'typescript'
import { describe, expect, it } from 'vitest'

const SRC = join(__dirname, '..')
const PHASE = /\bP\d\d[A-Z]?\b/

function files(dir: string, ext: RegExp): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = join(dir, e.name)
    if (e.isDirectory()) return files(p, ext)
    return ext.test(e.name) && !/\.test\.tsx?$/.test(e.name) ? [p] : []
  })
}

/** Strings a component can render: literals, template parts and JSX text. */
export function visibleStrings(code: string, name = 'x.tsx'): string[] {
  const sf = ts.createSourceFile(name, code, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
  const out: string[] = []
  const visit = (n: ts.Node) => {
    if (ts.isImportDeclaration(n) || ts.isExportDeclaration(n)) return
    if (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n) || ts.isJsxText(n)) out.push(n.text)
    else if (ts.isTemplateHead(n) || ts.isTemplateMiddle(n) || ts.isTemplateTail(n)) out.push(n.text)
    ts.forEachChild(n, visit)
  }
  visit(sf)
  return out
}

describe('no phase numbers in user-facing text', () => {
  it('finds strings and ignores comments', () => {
    const code = "// P16 comment\nconst a = 'Coming in P16'\nconst b = <p>{/* P10 */}from P08 on</p>\nconst c = `x ${a} P11`"
    expect(visibleStrings(code).filter((s) => PHASE.test(s))).toEqual(['Coming in P16', 'from P08 on', ' P11'])
  })

  it('holds for every source file', () => {
    const hits = files(SRC, /\.tsx?$/).flatMap((f) =>
      visibleStrings(readFileSync(f, 'utf8'), f)
        .filter((s) => PHASE.test(s))
        .map((s) => `${relative(SRC, f)}: ${s.trim().slice(0, 80)}`),
    )
    expect(hits).toEqual([])
  })

  it('holds for the help articles', () => {
    const hits = files(SRC, /\.md$/).filter((f) => PHASE.test(readFileSync(f, 'utf8')))
    expect(hits.map((f) => relative(SRC, f))).toEqual([])
  })
})
