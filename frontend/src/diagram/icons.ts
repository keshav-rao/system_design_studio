// Chooses which logo or icon represents a component.
import { ICONS } from './icons.gen.ts'
import { categoryOf, shapeOf, type DiagramNode } from './model.ts'

type Rule = [RegExp, string]
const first = (rules: Rule[], text: string) => rules.find(([re]) => re.test(text))?.[1]

// Vendor products. Order matters: specific names before the vendor's own name.
const PRODUCTS: Rule[] = [
  [/cloudfront/, 'awscloudfront'], [/\bsqs\b/, 'awssqs'], [/\bsns\b/, 'awssns'], [/dynamodb/, 'awsdynamodb'],
  [/aws-api-gateway|amazon api gateway/, 'awsapigateway'], [/lambda/, 'awslambda'], [/aws-s3|amazon s3|\bs3\b/, 'awss3'],
  [/azure/, 'azure'], [/google-cloud|google cloud|google-pubsub|pub\/sub|bigquery/, 'gcp'],
  [/kafka/, 'kafka'], [/rabbitmq/, 'rabbitmq'], [/celery/, 'celery'], [/temporal/, 'temporal'],
  [/postgres|pgbouncer|postgis/, 'postgresql'], [/mariadb/, 'mariadb'], [/mysql/, 'mysql'], [/mongo/, 'mongodb'],
  [/cassandra/, 'cassandra'], [/cockroach/, 'cockroachdb'], [/neo4j/, 'neo4j'], [/supabase/, 'supabase'],
  [/redis/, 'redis'], [/memcached/, 'memcached'], [/elasticsearch/, 'elasticsearch'], [/meilisearch/, 'meilisearch'],
  [/clickhouse/, 'clickhouse'], [/minio/, 'minio'], [/cloudflare/, 'cloudflare'],
  [/kong/, 'kong'], [/nginx/, 'nginx'], [/envoy/, 'envoy'], [/websocket/, 'websocket'],
  [/vercel/, 'vercel'], [/netlify/, 'netlify'], [/\brender\b/, 'render'], [/railway/, 'railway'],
  [/fastapi|python/, 'fastapi'], [/node-express|node\.js|express/, 'nodejs'], [/spring/, 'spring'], [/go-microservice|golang/, 'go'],
  [/keycloak|oauth2-provider/, 'keycloak'], [/auth0/, 'auth0'], [/jwt/, 'jwt'], [/vault/, 'vault'],
  [/opentelemetry/, 'opentelemetry'], [/prometheus/, 'prometheus'], [/grafana/, 'grafana'],
  [/stripe/, 'stripe'], [/twilio/, 'twilio'], [/kubernetes/, 'kubernetes'], [/docker|container$/, 'docker'],
]

// What a service does, for components that are not a vendor product.
const ROLES: Rule[] = [
  [/dead.?letter/, 'archive-x'], [/notif|push|alert|email/, 'bell'], [/moderat|auth|identity|permission/, 'shield-check'],
  [/drm|licen[sc]e|secret/, 'lock-keyhole'], [/entitle|subscription/, 'ticket-check'], [/payment|billing|checkout|wallet/, 'credit-card'],
  [/order|cart|catalog service|inventory/, 'shopping-cart'], [/transcod|encod/, 'clapperboard'], [/packag|manifest/, 'package'],
  [/thumbnail|image|photo/, 'image'], [/recommend|rank|\bml\b|\bai\b/, 'sparkles'], [/match|swipe|like/, 'heart'],
  [/social|comment|chat|messag/, 'message-circle'], [/ingest|telemetry|event/, 'radio'], [/analytic|view count|report|metric/, 'chart-column'],
  [/upload/, 'upload'], [/watch|playback|stream|video/, 'play'], [/search|discover|index/, 'search'],
  [/geo|location|map/, 'map-pin'], [/user|profile|account|channel/, 'user-round'], [/observab|monitor|log/, 'activity'],
]
const FALLBACK: Record<string, string> = {
  client: 'laptop', cdn: 'globe', gateway: 'waypoints', vm: 'server', worker: 'cog', queue: 'waypoints',
  database: 'database', warehouse: 'chart-column', cache: 'database', bucket: 'hard-drive', external: 'globe', band: 'activity', asset: 'server',
}

const configText = (n: DiagramNode, key: string) => (typeof n.config?.[key] === 'string' ? n.config[key] as string : '')
export const productOf = (n: DiagramNode) => configText(n, 'product')
export const hostingOf = (n: DiagramNode) => configText(n, 'hosting')

export const techLogo = (n: DiagramNode): string | undefined => {
  const named = first(PRODUCTS, n.slug.toLowerCase()) ?? first(PRODUCTS, (n.label ?? '').toLowerCase())
  if (named) return named
  // An unnamed relational store still deserves a recognisable database mark.
  return shapeOf(n) === 'database' && /relational|\bsql\b|\brdbms\b/.test(`${n.slug} ${n.label ?? ''} ${categoryOf(n)}`.toLowerCase()) ? 'mysql' : undefined
}

export function hostLogo(n: DiagramNode): string | undefined {
  const h = hostingOf(n).toLowerCase()
  return first([
    [/ecs/, 'awsecs'], [/eks/, 'awseks'], [/lambda/, 'awslambda'], [/aws/, 'aws'], [/azure aks|gke/, 'kubernetes'], [/azure/, 'azure'],
    [/cloud run/, 'cloudrun'], [/google cloud functions/, 'gcf'], [/google/, 'gcp'], [/render/, 'render'], [/railway/, 'railway'], [/vercel/, 'vercel'],
  ], h)
}

/** Icons drawn large in the middle of a component; devices and push may have several. */
export function iconsFor(n: DiagramNode): string[] {
  const kind = shapeOf(n)
  const text = `${n.slug} ${n.label ?? ''}`.toLowerCase()
  if (kind === 'client') {
    const named = (n.label ?? n.slug).toLowerCase()
    const devices = [
      /web|browser|laptop|desktop/.test(named) && 'laptop',
      /mobile|phone|android|ios|\bapp\b/.test(named.replace(/web app/g, 'web')) && 'smartphone',
      /\btv\b/.test(named) && 'tv',
    ].filter((x): x is string => !!x)
    return devices.length ? devices : ['laptop', 'smartphone']
  }
  if (kind === 'external') {
    const providers = [/fcm|firebase/.test(text) && 'firebase', /apns|apple/.test(text) && 'apple'].filter((x): x is string => !!x)
    if (providers.length) return /push/.test(text) ? [...providers, 'bell'] : providers
  }
  // A service shows what it does; its technology logo goes in the header.
  if (kind === 'vm' || kind === 'worker') {
    const role = first(ROLES, (n.label ?? n.slug).toLowerCase())
    return [role ?? techLogo(n) ?? FALLBACK[kind]]
  }
  if (/dead.?letter/.test(text)) return [techLogo(n) ?? 'archive-x', 'archive-x'].filter((x, i, a) => a.indexOf(x) === i)
  return [techLogo(n) ?? first(ROLES, (n.label ?? n.slug).toLowerCase()) ?? FALLBACK[kind]]
}

/** Icon scaled to fit a box, centred on (cx, cy). */
export function iconSvg(key: string, cx: number, cy: number, maxW: number, maxH: number): string {
  const icon = ICONS[key]
  if (!icon) return ''
  const k = Math.min(maxW / icon.w, maxH / icon.h)
  const w = Math.round(icon.w * k * 10) / 10
  const h = Math.round(icon.h * k * 10) / 10
  return `<svg data-icon="${key}" x="${Math.round((cx - w / 2) * 10) / 10}" y="${Math.round((cy - h / 2) * 10) / 10}" width="${w}" height="${h}" viewBox="0 0 ${icon.w} ${icon.h}">${icon.body}</svg>`
}

export function iconRow(keys: string[], cx: number, cy: number, size: number, gap = 8): string {
  const left = cx - ((keys.length - 1) * (size + gap)) / 2
  return keys.map((k, i) => iconSvg(k, left + i * (size + gap), cy, size, size)).join('')
}
