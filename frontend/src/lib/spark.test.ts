import { describe, expect, it } from 'vitest'
import { monotonePath, sparkShape, tooThin } from '@/lib/spark'

/** Every y of a path's commands (end points and control points). */
function ys(d: string): number[] {
  return [...d.matchAll(/(-?[\d.]+),(-?[\d.]+)/g)].map((m) => Number(m[2]))
}

describe('monotonePath', () => {
  it('passes through its points', () => {
    const d = monotonePath([[0, 10], [10, 0], [20, 5]]) // prettier-ignore
    expect(d.startsWith('M0,10')).toBe(true)
    expect(d).toContain(' 10,0')
    expect(d.endsWith(' 20,5')).toBe(true)
  })
  it('never leaves the range of the values (no price that was not there)', () => {
    const pts = [[0, 5], [1, 5], [2, 30], [3, 30], [4, 1], [5, 29], [6, 2]] as const // prettier-ignore
    for (const y of ys(monotonePath(pts))) {
      expect(y).toBeGreaterThanOrEqual(1)
      expect(y).toBeLessThanOrEqual(30)
    }
  })
  it('keeps a flat stretch flat', () => {
    expect(monotonePath([[0, 4], [3, 4]])).toBe('M0,4C1,4 2,4 3,4') // prettier-ignore
  })
  it('handles zero and one point', () => {
    expect(monotonePath([])).toBe('')
    expect(monotonePath([[2, 3]])).toBe('M2,3')
  })
})

describe('sparkShape', () => {
  it('needs two points', () => {
    expect(sparkShape([], 96, 30)).toBeNull()
    expect(sparkShape([[0, 100]], 96, 30)).toBeNull()
  })
  it('scales into the box, highest value at the top, and says which way it went', () => {
    const s = sparkShape([[0, 100], [1, 300], [2, 200]], 96, 30, 3)! // prettier-ignore
    expect(s.line.startsWith('M3,27')).toBe(true) // the lowest value at the bottom pad
    expect(s.line).toContain(' 48,3') // the highest at the top pad, mid-way
    expect(s.end).toEqual([93, 15])
    expect(s.down).toBe(false)
    expect(s.area.endsWith('L93,30L3,30Z')).toBe(true)
    expect(sparkShape([[0, 300], [1, 100]], 96, 30)!.down).toBe(true) // prettier-ignore
  })
  it('draws a constant series as a flat line in the middle', () => {
    const s = sparkShape([[0, 50], [5, 50]], 96, 30)! // prettier-ignore
    expect(s.line).toBe('M3,15C33,15 63,15 93,15')
    expect(s.down).toBe(false)
  })
  it('places a short history at the right of a fixed span', () => {
    const s = sparkShape([[40, 1], [41, 2]], 96, 30, 3, [0, 41])! // prettier-ignore
    expect(s.end[0]).toBe(93)
    expect(s.line.startsWith('M90.8')).toBe(true)
  })

  it('calls under a day of a 7-day span too thin for a line', () => {
    const week = [0, 41] as const
    expect(tooThin([[40, 100], [41, 90]], week)).toBe(true)
    expect(tooThin([[36, 100], [41, 90]], week)).toBe(true) // 5 steps of 4 h
    expect(tooThin([[35, 100], [41, 90]], week)).toBe(false) // 6 steps: a day
    expect(tooThin([[41, 90]], week)).toBe(false) // one point: no line at all, not "thin"
  })
})
