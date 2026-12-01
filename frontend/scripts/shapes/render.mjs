// Renders every draw.io shape to SVG in an offline headless browser.
// node scripts/shapes/render.mjs <drawio checkout> <chrome executable> <output.json>
import { createServer } from 'node:http'
import { spawn } from 'node:child_process'
import { mkdtempSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve, sep } from 'node:path'

const [checkout, chrome, output] = process.argv.slice(2)
const web = resolve(checkout, 'src/main/webapp')
const files = readdirSync(join(web, 'shapes'), { recursive: true })
  .map(String).filter(f => f.endsWith('.js')).map(f => f.split(sep).join('/')).sort()
let browser

const server = createServer((req, res) => {
  const url = decodeURIComponent(new URL(req.url, 'http://x').pathname)
  if (req.method === 'POST' && url === '/result') {
    const parts = []
    req.on('data', c => parts.push(c)).on('end', () => {
      const body = Buffer.concat(parts)
      writeFileSync(output, body)
      const r = JSON.parse(body.toString('utf8'))
      console.log(r.fatal ?? `${r.out.length} drawings, ${r.registered} registered shapes, ${r.entries} palette entries, ${r.errors.length} errors`)
      res.end()
      browser.kill()
      process.exit(r.fatal ? 1 : 0)
    })
    return
  }
  try {
    const type = url.endsWith('.js') ? 'text/javascript' : 'text/html'
    res.setHeader('content-type', `${type}; charset=utf-8`)
    if (url === '/') return void res.end(readFileSync(new URL('harness.html', import.meta.url)))
    if (url === '/files') return void res.end(JSON.stringify(files))
    const path = resolve(web, `.${url.replace(/^\/drawio/, '')}`)
    if (!url.startsWith('/drawio/') || !path.startsWith(web + sep)) throw new Error('outside checkout')
    res.end(readFileSync(path))
  } catch {
    res.writeHead(404)
    res.end()
  }
})
server.listen(0, '127.0.0.1', () => {
  const profile = mkdtempSync(join(tmpdir(), 'shapes-'))
  browser = spawn(chrome, [
    '--headless=new', '--disable-gpu', '--no-first-run', `--user-data-dir=${profile}`, '--remote-debugging-port=0',
    '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1', // third-party code gets no network
    `http://127.0.0.1:${server.address().port}/`,
  ], { stdio: 'ignore' })
})
setTimeout(() => { console.error('timed out'); browser?.kill(); process.exit(1) }, 540000)
