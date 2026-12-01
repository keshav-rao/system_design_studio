// Pixel-compares every converted shape with the original rendering.
// node scripts/shapes/compare.mjs <pairs.json> <chrome executable>
import { createServer } from 'node:http'
import { spawn } from 'node:child_process'
import { mkdtempSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const [pairs, chrome] = process.argv.slice(2)
const page = `<meta charset="utf-8"><script>
const draw = svg => new Promise((ok, bad) => { const i = new Image(); i.onload = () => {
  const c = document.createElement('canvas'); c.width = c.height = 120; const x = c.getContext('2d', { willReadFrequently: true })
  x.fillStyle = '#fff'; x.fillRect(0, 0, 120, 120); x.drawImage(i, 0, 0, 120, 120); ok(x.getImageData(0, 0, 120, 120).data) }
  i.onerror = () => bad(new Error('does not load')); i.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg) })
const blank = d => { for (let i = 0; i < d.length; i++) if (d[i] < 250) return false; return true }
;(async () => { const all = await (await fetch('/pairs')).json(), diff = [], empty = []
  for (const [shape, name, a, b] of all) { try { const p = await draw(a), q = await draw(b); let n = 0
    for (let i = 0; i < p.length; i += 4) if (Math.abs(p[i] - q[i]) + Math.abs(p[i + 1] - q[i + 1]) + Math.abs(p[i + 2] - q[i + 2]) > 60) n++
    if (n > 20) diff.push([shape, name, n]); if (blank(q)) empty.push([shape, name]) } catch (e) { diff.push([shape, name, e.message]) } }
  fetch('/result', { method: 'POST', body: JSON.stringify({ total: all.length, diff, empty }) }) })()
</script>`
let browser
const server = createServer((req, res) => {
  if (req.method !== 'POST') return void res.setHeader("content-type", req.url === "/pairs" ? "application/json" : "text/html").end(req.url === "/pairs" ? readFileSync(pairs) : page)
  const parts = []
  req.on('data', c => parts.push(c)).on('end', () => {
    const r = JSON.parse(Buffer.concat(parts).toString('utf8'))
    console.log(`${r.total} compared, ${r.diff.length} differ, ${r.empty.length} blank`)
    console.log(JSON.stringify(r.diff.slice(0, 25)), JSON.stringify(r.empty.slice(0, 40)))
    res.end(); browser.kill(); process.exit(r.diff.length ? 1 : 0)
  })
}).listen(0, '127.0.0.1', () => {
  browser = spawn(chrome, ['--headless=new', '--disable-gpu', '--no-first-run', `--user-data-dir=${mkdtempSync(join(tmpdir(), 'shapes-'))}`,
    '--remote-debugging-port=0', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1', `http://127.0.0.1:${server.address().port}/page.html`], { stdio: 'ignore' })
})
