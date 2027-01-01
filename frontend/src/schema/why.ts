// Explains, in plain words, why each connection and each schema sheet exists.
import { edgeText, flowOf, nodeName, shapeOf, type DiagramEdge, type DiagramNode } from '../diagram/model.ts'
import type { SchemaModel } from './schemaModel.ts'

const list = (names: string[], max = 4) =>
  names.length > max ? `${names.slice(0, max).join(', ')} and ${names.length - max} more` : names.join(', ')
const short = (n: DiagramNode) => nodeName(n).split(' · ')[0]

/** Why this connection is in the design; names the data it carries when the schema knows it. */
export function whyConnection(e: DiagramEdge, s: DiagramNode, t: DiagramNode, schema: SchemaModel): string {
  const own = e.id ? schema.whys?.[e.id] : undefined
  if (own) return own
  const [from, to] = [shapeOf(s), shapeOf(t)]
  const flow = flowOf(e, s, t)
  const text = `${edgeText(e, s, t)} ${s.label ?? ''} ${t.label ?? ''}`.toLowerCase()
  const [S, T] = [short(s), short(t)]

  if (from === 'band' || to === 'band') return `Makes ${from === 'band' ? T : S} visible to operators, so failures and slowdowns are noticed and traced.`
  if (/dead.?letter|dlq/.test(text)) return 'Sets aside messages that keep failing, so one bad message cannot block the rest and nothing is lost.'
  if (flow === 'event') {
    const events = schema.events.filter(x => x.producers.includes(s.id) && x.broker === t.id || x.consumers.includes(t.id) && x.broker === s.id).map(x => x.name)
    const what = events.length ? list(events) : 'the change'
    return to === 'queue'
      ? `${S} announces ${what} here instead of calling every interested service, so it stays fast when one of them is slow or down.`
      : `${T} reacts to ${what} at its own pace; if it stops, the messages wait for it.`
  }
  if (flow === 'data') {
    if (to === 'cache') return `Frequent reads are answered from memory, which keeps ${S} fast and shields the database from load.`
    if (to === 'warehouse') return 'Reporting queries are heavy, so they run on separate storage and never slow down the product.'
    const tables = schema.tables.filter(x => x.owner === s.id && x.store === t.id).map(x => x.name)
    if (tables.length) return `${S} owns ${list(tables)} and is the only service that writes them, so the rules for that data live in one place.`
    if (schema.stores.some(x => x.store === t.id && x.kind === 'index')) return 'Text and filter searches need an index; the main database would be too slow for them.'
    return `${S} needs durable data from ${T} to do its work.`
  }
  if (flow === 'media') {
    if (from === 'client' && to === 'bucket') return 'Large files go straight to storage with a short-lived permission, so application servers never carry them.'
    if (from === 'client' && to === 'cdn') return 'Content is fetched from a nearby edge location, which is faster for people and cheaper for the platform.'
    if (from === 'cdn' && to === 'client') return 'Delivers content from close to the viewer, so playback and pages start quickly.'
    if (from === 'cdn' || to === 'cdn') return 'The edge reads the original only when it has no copy, which protects storage from repeated traffic.'
    if (/read|fetch|source/.test(text)) return `${S} needs the stored file itself to do its work.`
    return `Finished files are kept in object storage because it is durable and inexpensive at any size.`
  }
  if (flow === 'realtime') return to === 'client'
    ? 'People see changes immediately, without the app asking again and again.'
    : from === 'gateway' ? 'An open connection must be authenticated once before live updates can be sent over it.'
      : `${S} hands new activity to the component that holds the open connections.`
  if (flow === 'external') return `Reaching people's devices needs ${T}; keeping it behind ${S} means it can be retried or replaced without touching other services.`
  if (to === 'client') return `Completes the request: gives the app what it needs for its next step.`
  if (from === 'client') return to === 'gateway'
    ? 'One front door for every request, so sign-in checks, rate limits and routing happen in a single place.'
    : `The app starts here and receives what it needs to run.`
  if (/auth|identity|token/.test(`${t.id} ${t.label}`.toLowerCase())) return 'Every request must be tied to a verified account before any service acts on it.'
  if (from === 'gateway') return `Sends this kind of request to the one service responsible for it; callers never need to know where ${T} runs.`
  if (to === 'gateway') return `Traffic enters the platform through the same controls as every other caller.`
  if (from === 'worker' || to === 'worker') return `Splits slow processing into stages, so each can be retried and scaled separately.`
  if (/entitle|authoriz|permission|access/.test(text)) return `${S} must not continue until access has been confirmed by the service that owns the rules.`
  return `${S} asks ${T} because ${T} owns that decision or data; duplicating it would let the two disagree.`
}

export const SHEET_WHY = {
  workflow: { title: 'App logic workflow', why: 'Shows the end-to-end user journey across screens, decision branches, system/async actions, and error recovery paths so product behavior matches the architecture.' },
  lld: { title: '0. Low-level design (UML)', why: 'Shows object-oriented classes, interfaces, design patterns, and SOLID boundaries derived from the services above so engineers can implement each module cleanly.' },
  connections: { title: 'Connections explained', why: 'The numbers match the numbers on the arrows above. Read this to learn what each arrow does and why it is needed.' },
  data: { title: '1. Data model', why: 'Shows every table, who owns it and how tables relate. It is here so that nobody stores the same fact in two places, and so the database can be created correctly the first time.' },
  events: { title: '2. Event contracts', why: 'Shows what services announce to each other and who listens. It is here because senders and receivers are built separately and must agree on the exact fields.' },
  apis: { title: '3. API contracts', why: 'Lists every request a service accepts and what it answers. It is here so the app and each service can be built at the same time and still fit together.' },
  cost: { title: 'Approximate cost', why: 'Shows what this architecture would cost each month and why. It is here so that cost is part of the design decision. Prices come from the providers; nothing is guessed.' },
  notes: { title: 'Notes', why: 'Your own remarks. They travel with the project and are included for the agent.' },
  stores: { title: '4. Caches, files, search and analytics', why: 'Describes data kept outside the main database. It is here because these copies need clear names, lifetimes and a known source to be rebuilt from.' },
} as const
export type SheetId = keyof typeof SHEET_WHY
