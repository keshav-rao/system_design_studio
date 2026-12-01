// Standard machine-readable formats: OpenAPI, JSON Schema, AsyncAPI, Mermaid.
import { edgeText, isAsync, nodeName, shapeOf, type DiagramEdge, type DiagramNode } from '../diagram/model.ts'
import type { Column, SchemaModel } from '../schema/schemaModel.ts'

type Json = Record<string, unknown>
const kebab = (s: string) => s.replace(/([a-z])([A-Z])/g, '$1-$2').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'item'

function jsonType(c: Column): Json {
  const base: Record<string, Json> = {
    id: { type: 'string', format: 'uuid' }, str: { type: 'string' }, text: { type: 'string' }, int: { type: 'integer' }, big: { type: 'integer', format: 'int64' },
    bool: { type: 'boolean' }, ts: { type: 'string', format: 'date-time' }, date: { type: 'string', format: 'date' }, json: { type: 'object' },
    money: { type: 'string', pattern: '^-?\\d+(\\.\\d{1,2})?$', description: 'Decimal as a string, never a float' }, float: { type: 'number' },
  }
  const t = { ...(base[c.type] ?? { type: 'string' }), ...(c.options ? { enum: c.options } : {}) } as Json
  return c.nullable ? { ...t, type: [t.type as string, 'null'] } : t
}

/** Types for API fields, which the design names but does not type. */
function fieldType(name: string): Json {
  const n = name.toLowerCase()
  if (/\[\]$/.test(n) || /^(items|events|profiles|suggestions|series|results|member_ids)$/.test(n)) return { type: 'array', items: n === 'member_ids' ? { type: 'string', format: 'uuid' } : { type: 'object' }, ...(n === 'events' ? { maxItems: 100 } : {}) }
  if (/^next_cursor$/.test(n)) return { type: ['string', 'null'] }
  if (/_id$|^id$/.test(n)) return { type: 'string', format: 'uuid' }
  if (/_at$|^(from|to|before)$/.test(n)) return { type: 'string', format: 'date-time' }
  if (/url$/.test(n)) return { type: 'string', format: 'uri' }
  if (/^(limit|position|quantity|size_bytes|expires_in|accepted|rejected|position_s)$/.test(n)) return { type: 'integer' }
  if (/^(allowed|recorded)$/.test(n)) return { type: 'boolean' }
  if (n === 'email') return { type: 'string', format: 'email' }
  if (/^(user|channel|comment|profile|conversation|subscription|product|order|payment|transfer|video|preferences|data|address)$/.test(n)) return { type: 'object' }
  return { type: 'string' }
}
const fields = (s: string) => s.split(',').map(x => x.trim()).filter(x => x && x !== '-').map(x => x.replace(/\s*\(.*\)$/, '').replace(/\[\]$/, ''))

export function openApi(title: string, version: number, schema: SchemaModel, nodes: DiagramNode[]): Json {
  const name = (id: string) => nodeName(nodes.find(n => n.id === id)!)
  const paths: Record<string, Json> = {}
  for (const api of schema.apis) for (const e of api.endpoints) {
    if (e.method === 'WS') continue
    const inPath = [...e.path.matchAll(/\{(\w+)\}/g)].map(m => m[1])
    const names = fields(e.request)
    const headers = names.filter(n => /^Idempotency-Key$/i.test(n))
    const rest = names.filter(n => !headers.includes(n) && !inPath.includes(n))
    const query = e.method === 'GET' || e.method === 'DELETE' ? rest : []
    const body = query.length ? [] : rest
    const status = /^(\d{3})\b/.exec(e.response)?.[1]
    const answer = status ? [] : fields(e.response)
    const code = status ?? (e.method === 'POST' && !/check|login|refresh|logout|events$/.test(e.path) ? '201' : '200')
    const object = (list: string[]) => ({ type: 'object', required: list, properties: Object.fromEntries(list.map(f => [f, fieldType(f)])) })
    const error = { description: 'Problem', content: { 'application/problem+json': { schema: { $ref: '#/components/schemas/Problem' } } } }
    paths[e.path] = {
      ...paths[e.path],
      [e.method.toLowerCase()]: {
        operationId: `${e.method.toLowerCase()}_${e.path.replace(/[{}]/g, '').replace(/[^a-zA-Z0-9]+/g, '_').replace(/^_|_$/g, '')}`,
        tags: [name(api.service)],
        summary: `${e.method} ${e.path}`,
        'x-owner-component': api.service,
        'x-called-by': api.callers,
        ...(e.path.startsWith('/v1/auth/') || e.path === '/{code}' ? { security: [] } : e.path.startsWith('/internal/') ? { security: [{ serviceIdentity: [] }] } : {}),
        ...(inPath.length + query.length + headers.length ? {
          parameters: [
            ...inPath.map(p => ({ name: p, in: 'path', required: true, schema: p === 'code' ? { type: 'string' } : { type: 'string', format: 'uuid' } })),
            ...query.map(p => ({ name: p, in: 'query', required: p === 'q' || p === 'user_id', schema: fieldType(p) })),
            ...headers.map(p => ({ name: p, in: 'header', required: true, schema: { type: 'string' } })),
          ],
        } : {}),
        ...(body.length ? { requestBody: { required: true, content: { 'application/json': { schema: object(body) } } } } : {}),
        responses: { [code]: { description: status ? e.response : 'Success', ...(answer.length ? { content: { 'application/json': { schema: object(answer) } } } : {}) }, 400: error, 401: error, 500: error },
      },
    }
  }
  return {
    openapi: '3.1.0', info: { title, version: String(version), description: 'Draft derived from the architecture. Field types are inferred from names; refine them, but keep paths and field names.' },
    security: [{ bearer: [] }], paths,
    components: {
      securitySchemes: { bearer: { type: 'http', scheme: 'bearer', bearerFormat: 'JWT' }, serviceIdentity: { type: 'http', scheme: 'bearer', description: 'Service-to-service token or mTLS' } },
      schemas: { Problem: { type: 'object', required: ['type', 'title', 'status'], properties: { type: { type: 'string' }, title: { type: 'string' }, status: { type: 'integer' }, detail: { type: 'string' }, trace_id: { type: 'string' } } } },
    },
  }
}

export function eventSchemas(schema: SchemaModel): Record<string, Json> {
  return Object.fromEntries(schema.events.map(e => [`${kebab(e.name)}.schema.json`, {
    $schema: 'https://json-schema.org/draft/2020-12/schema', title: e.name, type: 'object', additionalProperties: false,
    required: e.fields.filter(f => !f.nullable).map(f => f.name),
    properties: { ...Object.fromEntries(e.fields.map(f => [f.name, jsonType(f)])), event_type: { const: e.name } },
    'x-topic': e.topic, 'x-partition-key': e.key, 'x-producers': e.producers, 'x-consumers': e.consumers, ...(e.proposed ? { 'x-proposed': true } : {}),
  }]))
}

export function asyncApi(title: string, version: number, schema: SchemaModel): Json {
  const id = (s: string) => s.replace(/[^a-zA-Z0-9]/g, '_')
  return {
    asyncapi: '3.0.0', info: { title, version: String(version) },
    channels: Object.fromEntries(schema.events.map(e => [id(e.topic), { address: e.topic, messages: { [e.name]: { payload: { $ref: `./events/${kebab(e.name)}.schema.json` } } } }])),
    operations: Object.fromEntries(schema.events.flatMap(e => [
      ...e.producers.map(p => [`${id(p)}_sends_${e.name}`, { action: 'send', channel: { $ref: `#/channels/${id(e.topic)}` } }]),
      ...e.consumers.map(c => [`${id(c)}_receives_${e.name}`, { action: 'receive', channel: { $ref: `#/channels/${id(e.topic)}` } }]),
    ])),
  }
}

/** A diagram any text model can read. Ids are positional, so names cannot break the syntax. */
export function mermaid(nodes: DiagramNode[], edges: DiagramEdge[]): string {
  const id = new Map(nodes.map((n, i) => [n.id, `n${i}`]))
  const safe = (s: string) => s.replace(/["<>&#;\r\n`]/g, ' ').replace(/\s+/g, ' ').trim()
  const shape = (n: DiagramNode): [string, string] => {
    switch (shapeOf(n)) {
      case 'database': case 'cache': case 'bucket': case 'warehouse': return ['[(', ')]']
      case 'queue': return ['[[', ']]']
      case 'client': case 'external': return ['([', '])']
      case 'gateway': case 'cdn': return ['{{', '}}']
      default: return ['[', ']']
    }
  }
  return ['flowchart LR', ...nodes.map(n => `  ${id.get(n.id)}${shape(n)[0]}"${safe(nodeName(n))}"${shape(n)[1]}`),
    ...edges.flatMap((e, i) => {
      const [s, t] = [nodes.find(n => n.id === e.source_id), nodes.find(n => n.id === e.target_id)]
      return s && t ? [`  ${id.get(s.id)} ${isAsync(e, s, t) ? '-.->' : '-->'}|"${i + 1}. ${safe(edgeText(e, s, t))}"| ${id.get(t.id)}`] : []
    })].join('\n') + '\n'
}
