import { it, expect } from 'vitest'
import { readdirSync, readFileSync } from 'node:fs'
import { basename, dirname, join } from 'node:path'

// Order in which Vite tries extensions when an import leaves it out.
const EXTENSIONS = ['', '.mjs', '.js', '.mts', '.ts', '.jsx', '.tsx', '.json']
const IMPORT = /(?:from|import|import\()\s*['"](\.[^'"]+)['"]/g

const resolve = (names, wanted, same) => {
  for (const ext of EXTENSIONS) {
    const hit = names.find((name) => same(name, wanted + ext))
    if (hit) return hit
  }
  return null
}

// Windows and macOS ignore letter case in file names: there "./GraphTrace" finds graphTrace.js before GraphTrace.jsx.
// Linux does not, so only this test catches it there. The fix is to write the extension in the import.
it('every relative import finds the same file whether or not the disk ignores letter case', () => {
  const wrong = []
  for (const file of readdirSync('src', { recursive: true }).map(String).filter((f) => /\.jsx?$/.test(f))) {
    const path = join('src', file)
    for (const [, target] of readFileSync(path, 'utf-8').matchAll(IMPORT)) {
      const full = join(dirname(path), target)
      const names = readdirSync(dirname(full), { withFileTypes: true }).filter((e) => e.isFile()).map((e) => e.name)
      const exact = resolve(names, basename(full), (a, b) => a === b)
      const loose = resolve(names, basename(full), (a, b) => a.toLowerCase() === b.toLowerCase())
      if (exact !== loose) wrong.push(`${path}: '${target}' is ${exact}, but ${loose} on Windows`)
    }
  }
  expect(wrong).toEqual([])
})
