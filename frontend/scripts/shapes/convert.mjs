// Cleans the rendered shapes and writes them to public/shapes.
// node scripts/shapes/convert.mjs <drawio checkout> <render output.json>
import { createHash } from 'node:crypto'
import { copyFileSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const [checkout, input, pairsFile] = process.argv.slice(2)
const web = join(checkout, 'src/main/webapp')
const target = new URL('../../public/shapes/', import.meta.url)
const { out, owner } = JSON.parse(readFileSync(input, 'utf8'))

const LIBRARIES = {
  'bpmn/mxBpmnShape2': 'BPMN', 'emoji/mxEmoji': 'Emoji', 'er/mxER': 'Entity Relation', 'ios7/mxIOS7Ui': 'iOS 7 UI',
  'mockup/mxMockupButtons': 'Mockup Buttons', 'mockup/mxMockupContainers': 'Mockup Containers', 'mockup/mxMockupForms': 'Mockup Forms',
  'mockup/mxMockupGraphics': 'Mockup Graphics', 'mockup/mxMockupiOS': 'Mockup iOS', 'mockup/mxMockupMarkup': 'Mockup Markup',
  'mockup/mxMockupMisc': 'Mockup Misc', 'mockup/mxMockupNavigation': 'Mockup Navigation', 'mockup/mxMockupText': 'Mockup Text',
  mxAndroid: 'Android', mxArchiMate: 'ArchiMate 2', mxArchiMate3: 'ArchiMate 3', mxArchiMate4: 'ArchiMate 4', mxArrows: 'Arrows',
  mxAtlassian: 'Atlassian', mxAtlassian2: 'Atlassian 2', mxAWS3D: 'AWS 3D', mxAWS4: 'AWS', mxBasic: 'Basic', mxBootstrap: 'Bootstrap',
  mxC4: 'C4', mxCabinets: 'Cabinets', mxCisco19: 'Cisco 19', mxCiscoSafe: 'Cisco SAFE', mxCloudflare: 'Cloudflare', mxDFD: 'Data Flow',
  mxEip: 'Enterprise Integration', mxElectrical: 'Electrical', mxFloorplan: 'Floor Plan', mxFlowchart: 'Flowchart', mxGCP2: 'Google Cloud',
  mxGmdl: 'Material Design', mxIBM: 'IBM', mxInfographic: 'Infographic', mxKubernetes: 'Kubernetes', mxLeanMap: 'Lean Mapping',
  mxNetworks: 'Networks', mxNetworks2: 'Networks 2', mxSAP: 'SAP', mxSysML: 'SysML', mxUML25: 'UML 2.5',
  'pid2/mxPidInstruments': 'P&ID Instruments', 'pid2/mxPidMisc': 'P&ID Misc', 'pid2/mxPidValves': 'P&ID Valves', 'rack/mxRack': 'Rack',
}
const slug = s => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')
const words = s => s.replace(/[_-]+/g, ' ').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/\s+/g, ' ').trim().replace(/^./, c => c.toUpperCase())

/** Replaces f(a, b) with one of its arguments, coping with nested parentheses. */
function pick(css, name, index) {
  for (let at; (at = css.lastIndexOf(`${name}(`)) >= 0;) {
    let depth = 0
    let end = at + name.length
    const cuts = [end + 1]
    for (; end < css.length; end++) {
      if (css[end] === '(') depth++
      else if (css[end] === ')' && --depth === 0) break
      else if (css[end] === ',' && depth === 1) cuts.push(end + 1)
    }
    const args = cuts.map((c, i) => css.slice(c, (cuts[i + 1] ?? end + 1) - 1).trim())
    css = css.slice(0, at) + (args[index] ?? 'none') + css.slice(end + 1)
  }
  return css
}

const MIME = { svg: 'image/svg+xml', png: 'image/png', jpg: 'image/jpeg', gif: 'image/gif' }
function inlineImages(svg) {
  return svg.replace(/(xlink:href|href)="(https?:\/\/127\.0\.0\.1:\d+)?\/drawio\/([^"]+)"/g, (_, attr, _host, path) => {
    const data = readFileSync(join(web, decodeURIComponent(path)))
    return `${attr}="data:${MIME[path.split('.').pop().toLowerCase()]};base64,${data.toString('base64')}"`
  })
}

function clean(raw) {
  let s = inlineImages(raw)
    .replace(/<style[^>]*>[\s\S]*?<\/style>/g, m => (m.includes('--ge-adaptive') ? '' : pick(m, 'light-dark', 0)))
    // --mx-* colours are set inside the same file and must survive; editor theme variables must not.
    .replace(/var\((?=--mx-)/g, 'MXVAR(')
    .replace(/ style="[^"]*"/g, m => pick(pick(m, 'light-dark', 0), 'var', 1))
    .replace(/ data-cell-id="[^"]*"| pointer-events="[^"]*"| id="ge-svg-[^"]*"| content="[^"]*"/g, '')
    // A style that only repeats the attribute before it adds nothing.
    .replace(/(<[^>]*?) style="([^"]*)"/g, (m, head, css) => {
      const left = css.split(';').map(x => x.trim()).filter(x => {
        const [k, v] = x.split(':').map(y => y?.trim().toLowerCase())
        return k && k !== 'color-scheme' && !(k.startsWith('background') && v === 'transparent') && !head.toLowerCase().includes(` ${k}="${v}"`)
      })
      return left.length ? `${head} style="${left.join(';')}"` : head
    })
    .replace(/<defs\s*\/>/g, '')
    .replace(/MXVAR\(/g, 'var(')
  if (!s.includes('<style')) s = s.replace(/ class="[^"]*"/g, '')
  for (let before; before !== s;) { before = s; s = s.replace(/<g>\s*<\/g>|<g\/>/g, '') }
  if (!s.includes('xlink:href')) s = s.replace(/ xmlns:xlink="[^"]*"/, '')
  return s.replace(/ version="1\.1"/, '')
}

const UNSAFE = /<(script|foreignObject|iframe|a|animate|set)\b|\son\w+\s*=|javascript:|(?:href|src)="(?!data:image\/|#)|url\((?!#|"#|'#|&quot;#)|@import/i
rmSync(target, { recursive: true, force: true })
mkdirSync(target, { recursive: true })
const libraries = []
const seen = new Map()
const skipped = []
const pairs = []
let bytes = 0

const add = (file, shape, name, svg, w, h, key) => {
  const library = LIBRARIES[file] ?? words(file.split('/').pop().replace(/^mx/, ''))
  const lib = slug(library)
  let entry = libraries.find(l => l.id === lib)
  if (!entry) { libraries.push(entry = { id: lib, name: library, shapes: [] }); mkdirSync(new URL(`${lib}/`, target), { recursive: true }) }
  // IDs come from the shape's definition, not its bytes: saved diagrams must survive a regeneration.
  const hash = createHash('sha256').update(`${shape}|${key}`).digest('hex').slice(0, 8)
  const base = `${slug(name).slice(0, 48).replace(/-$/, '') || 'shape'}-${hash}`
  let id = base
  // Same definition, different drawing (e.g. connector routes): keep both.
  for (let n = 2; seen.has(`${lib}/${id}`); n++) {
    if (seen.get(`${lib}/${id}`) === svg) return skipped.push([shape, 'duplicate'])
    id = `${base}-${n}`
  }
  seen.set(`${lib}/${id}`, svg)
  writeFileSync(new URL(`${lib}/${id}.svg`, target), svg)
  bytes += svg.length
  entry.shapes.push([id, name, Math.round(w), Math.round(h)])
  return true
}

const present = new Set()
for (const o of out) {
  if (o.shape === 'mxgraph.emoji' && o.src === 'default') continue
  if (!o.n || !(o.w > 0) || !(o.h > 0)) { skipped.push([o.shape, 'draws nothing']); continue }
  const svg = clean(o.svg)
  const bad = svg.match(UNSAFE)
  if (bad) { skipped.push([o.shape, `unsafe: ${bad[0]}`]); continue }
  const icon = /(?:resIcon|prIcon|grIcon|appIcon|symbol)=(?:mxgraph\.)?([^;"]+)/.exec(o.key)?.[1].split('.').pop()
  const name = words(o.title || icon || o.shape.split('.').pop()).slice(0, 80)
  add(o.file.replace(/\.js$/, ''), o.shape, name, svg, o.w, o.h, o.key)
  present.add(o.shape)
  pairs.push([o.shape, name, inlineImages(o.svg), svg])
}
if (pairsFile) writeFileSync(pairsFile, JSON.stringify(pairs)) // for scripts/shapes/compare.mjs
// The emoji shape draws one character chosen by name.
const emoji = readFileSync(join(web, 'shapes/emoji/mxEmoji.js'), 'utf8')
for (const [, key, char] of emoji.matchAll(/^\s*'([a-z0-9_]+)':\s*'([^'\\]+)'/gmu)) {
  if (char.length > 24 || /[<>&\w]{2,}/.test(char)) continue
  add('emoji/mxEmoji', 'mxgraph.emoji', words(key),
    `<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64"><text x="32" y="50" font-size="48" text-anchor="middle" font-family="Segoe UI Emoji,Apple Color Emoji,Noto Color Emoji,sans-serif">${char}</text></svg>`, 64, 64, key)
  present.add('mxgraph.emoji')
}

libraries.sort((a, b) => a.name.localeCompare(b.name))
writeFileSync(new URL('index.json', target), JSON.stringify(libraries))
copyFileSync(join(checkout, 'LICENSE'), new URL('LICENSE-APACHE-2.0.txt', target))
writeFileSync(new URL('NOTICE.txt', target), `Shapes converted from the draw.io project (https://github.com/jgraph/drawio), Copyright JGraph Ltd and draw.io AG.
Converted to SVG from src/main/webapp/shapes; this is a modified form of the originals. Source code licence: see LICENSE-APACHE-2.0.txt.
This project is not affiliated with or endorsed by draw.io. Product names and logos belong to their owners.

Terms of src/main/webapp/shapes/LICENSE:

${readFileSync(join(web, 'shapes/LICENSE'), 'utf8')}
`)
const count = libraries.reduce((n, l) => n + l.shapes.length, 0)
const missing = Object.keys(owner).filter(s => !present.has(s))
console.log(`${count} shapes in ${libraries.length} libraries, ${(bytes / 1e6).toFixed(1)} MB; ${present.size}/${Object.keys(owner).length} source shapes`)
console.log('missing:', missing.map(m => `${m} (${skipped.find(s => s[0] === m)?.[1] ?? 'not drawn'})`))
const reasons = {}
for (const [, why] of skipped) reasons[why] = (reasons[why] ?? 0) + 1
console.log('skipped:', reasons)
