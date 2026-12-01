// Minimal ZIP writer (stored, UTF-8 names): enough for a few hundred text files.
const TABLE = Uint32Array.from({ length: 256 }, (_, n) => {
  for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1
  return n >>> 0
})
const crc32 = (data: Uint8Array) => {
  let c = 0xffffffff
  for (const b of data) c = TABLE[(c ^ b) & 255] ^ (c >>> 8)
  return (c ^ 0xffffffff) >>> 0
}

export function zip(files: Record<string, string>, date = new Date()): Uint8Array {
  const enc = new TextEncoder()
  const time = (date.getHours() << 11) | (date.getMinutes() << 5) | (date.getSeconds() >> 1)
  const day = ((date.getFullYear() - 1980) << 9) | ((date.getMonth() + 1) << 5) | date.getDate()
  const parts: Uint8Array[] = []
  const central: Uint8Array[] = []
  let offset = 0
  for (const [path, text] of Object.entries(files)) {
    if (path.startsWith('/') || path.includes('..') || path.includes('\\')) throw new Error(`Unsafe path: ${path}`)
    const name = enc.encode(path)
    const data = enc.encode(text)
    // version, flags (UTF-8), method, time, date, crc, sizes, name length, extra length
    const common = new DataView(new ArrayBuffer(26))
    common.setUint16(0, 20, true); common.setUint16(2, 0x0800, true); common.setUint16(4, 0, true)
    common.setUint16(6, time, true); common.setUint16(8, day, true); common.setUint32(10, crc32(data), true)
    common.setUint32(14, data.length, true); common.setUint32(18, data.length, true); common.setUint16(22, name.length, true)
    const shared = new Uint8Array(common.buffer)
    const local = new Uint8Array(30 + name.length)
    new DataView(local.buffer).setUint32(0, 0x04034b50, true)
    local.set(shared, 4); local.set(name, 30)
    const entry = new Uint8Array(46 + name.length)
    const view = new DataView(entry.buffer)
    view.setUint32(0, 0x02014b50, true); view.setUint16(4, 20, true)
    entry.set(shared, 6); view.setUint32(42, offset, true); entry.set(name, 46)
    parts.push(local, data); central.push(entry)
    offset += local.length + data.length
  }
  const size = central.reduce((n, c) => n + c.length, 0)
  const end = new DataView(new ArrayBuffer(22))
  end.setUint32(0, 0x06054b50, true); end.setUint16(8, central.length, true); end.setUint16(10, central.length, true)
  end.setUint32(12, size, true); end.setUint32(16, offset, true)
  const out = new Uint8Array(offset + size + 22)
  let at = 0
  for (const p of [...parts, ...central, new Uint8Array(end.buffer)]) { out.set(p, at); at += p.length }
  return out
}
