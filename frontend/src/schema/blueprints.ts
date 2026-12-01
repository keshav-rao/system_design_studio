// Reference data models per business capability, written in a compact notation.
// Column: "name type flags". Types: id ref str text int big bool ts date json money float, or (a|b) for a closed set.
// Flags: pk, uq, null, ix, >table (reference). An undeclared reference type is inherited from its target.

export interface Blueprint {
  id: string
  context: string
  /** Matches the service that owns these records. */
  owner: RegExp
  /** Matches the product description, for designs with one undivided application service. */
  topic?: RegExp
  tables: Record<string, string>
  apis?: string[] // "METHOD /path | request | response"
  produces?: Record<string, string> // event -> payload fields
  cache?: string[] // "key | value | ttl | note"
}

export const BLUEPRINTS: Blueprint[] = [
  {
    id: 'identity', context: 'Identity', owner: /\bauth|identity|login|sign.?in|keycloak|jwt/, topic: /./,
    tables: {
      accounts: 'id id pk, email str uq, password_hash str null, status (active|locked|deleted), created_at ts',
      sessions: 'id id pk, account_id >accounts ix, refresh_token_hash str uq, expires_at ts, revoked_at ts null',
    },
    apis: ['POST /v1/auth/login | email, password | access_token, expires_in', 'POST /v1/auth/refresh | refresh_token | access_token', 'POST /v1/auth/logout | session_id | 204 No Content'],
    cache: ['session:{session_id} | account_id, scopes | 15 min | Token introspection'],
  },
  {
    id: 'channel', context: 'Users & Channels', owner: /user.*channel|channel service|creator/, topic: /youtube|creator|channel/,
    tables: {
      users: 'id id pk, account_id >accounts uq, display_name str, country str null, restricted_mode bool, created_at ts',
      channels: 'id id pk, owner_user_id >users ix, handle str uq, title str, description text null, created_at ts',
      channel_subscriptions: 'user_id >users pk, channel_id >channels pk ix, notify (all|personalised|none), created_at ts',
    },
    apis: ['GET /v1/users/me | - | user', 'PATCH /v1/channels/{id} | title, description | channel', 'PUT /v1/channels/{id}/subscription | notify | 204 No Content'],
  },
  {
    id: 'upload', context: 'Video Catalog', owner: /upload/, topic: /video/,
    tables: {
      videos: 'id id pk, channel_id >channels ix, title str, description text null, visibility (public|unlisted|private), status (uploading|review|processing|published|rejected) ix, duration_s int null, published_at ts null, created_at ts',
      upload_sessions: 'id id pk, video_id >videos ix, object_key str uq, size_bytes big, checksum_sha256 str, idempotency_key str uq, expires_at ts',
      video_renditions: 'video_id >videos pk, profile str pk, codec str, bitrate_kbps int, manifest_key str',
    },
    apis: ['POST /v1/uploads | title, size_bytes, checksum_sha256 | upload_id, signed_url, expires_at', 'GET /v1/uploads/{id} | - | status, video_id'],
  },
  {
    id: 'moderation', context: 'Moderation', owner: /moderat/,
    tables: { moderation_decisions: 'id id pk, video_id >videos ix, decision (approved|rejected|escalated), policy_code str null, reviewer str, decided_at ts' },
    produces: { ModerationDecided: 'video_id id, decision str, policy_code str null' },
  },
  {
    id: 'watch', context: 'Viewing', owner: /watch service|viewing/,
    tables: { watch_history: 'user_id >users pk, video_id >videos pk, position_s int, completed bool, updated_at ts ix' },
    apis: ['GET /internal/watch/{video_id} | user_id | video, position_s'],
    cache: ['video:{video_id}:meta | title, channel_id, duration_s, status | 5 min | Read-through; evict on VideoReady', 'user:{user_id}:watch:{video_id} | position_s | 24 h | Resume position'],
  },
  {
    id: 'playback', context: 'Playback', owner: /playback session/, tables: {},
    apis: ['POST /v1/playback-sessions | video_id, device | session_id, signed_manifest_url, expires_at'],
    cache: ['playback:{session_id} | user_id, video_id, device | 4 h | Session state'],
  },
  {
    id: 'drm', context: 'Content Protection', owner: /\bdrm\b|licen[sc]e/, tables: {},
    apis: ['POST /v1/licenses | session_id, challenge | license, expires_at'],
  },
  {
    id: 'entitlement', context: 'Access & Plans', owner: /entitle/,
    tables: {
      plans: 'id id pk, code str uq, name str, price money, currency str',
      entitlements: 'id id pk, user_id >users ix, plan_id >plans ix, valid_from ts, valid_to ts null',
      video_access_rules: 'video_id >videos pk, country str pk, rule (allow|deny|age_gate)',
    },
    apis: ['POST /internal/entitlements/check | user_id, video_id, country | allowed, reason'],
  },
  {
    id: 'social', context: 'Community', owner: /social|comment|reaction/,
    tables: {
      comments: 'id id pk, video_id >videos ix, author_user_id >users ix, parent_comment_id >comments null ix, body text, status (visible|held|removed), created_at ts ix',
      reactions: 'user_id >users pk, video_id >videos pk ix, kind (like|dislike), created_at ts',
    },
    apis: ['POST /v1/videos/{id}/comments | body, parent_comment_id | comment', 'GET /v1/videos/{id}/comments | cursor, limit | items, next_cursor', 'PUT /v1/videos/{id}/reaction | kind | 204 No Content'],
    produces: { CommentCreated: 'comment_id id, video_id id, author_user_id id, parent_comment_id id null', LikeCreated: 'video_id id, user_id id, kind str' },
  },
  {
    id: 'search', context: 'Search', owner: /search service|search api/, tables: {},
    apis: ['GET /v1/search | q, type, cursor | items, next_cursor', 'GET /v1/search/suggest | q | suggestions'],
  },
  {
    id: 'recommend', context: 'Recommendations', owner: /recommend/, tables: {},
    apis: ['GET /v1/feed | cursor, limit | items, next_cursor'],
    cache: ['rec:user:{user_id} | ranked video_id list | 30 min | Rebuilt from events', 'rec:video:{video_id}:similar | video_id list | 6 h | Rebuilt from events'],
  },
  {
    id: 'ingestion', context: 'Telemetry', owner: /ingestion|telemetry/, tables: {},
    apis: ['POST /v1/playback-events | events[] (max 100) | accepted, rejected'],
    produces: { PlaybackRecorded: 'user_id id, video_id id, session_id id, position_s int, buffer_ms int, client_ts ts' },
  },
  { id: 'analytics', context: 'Analytics', owner: /analytics/, tables: {}, apis: ['GET /v1/channels/{id}/metrics | from, to, grain | series'] },
  {
    id: 'packaging', context: 'Media Processing', owner: /packag|manifest/, tables: {},
    produces: { VideoReady: 'video_id id, manifest_key str, renditions json, duration_s int' },
  },
  {
    id: 'profile', context: 'Profiles', owner: /profile/, topic: /dating|tinder|social network/,
    tables: {
      profiles: 'id id pk, account_id >accounts uq, display_name str, birth_date date, bio text null, latitude float null, longitude float null, updated_at ts',
      profile_photos: 'id id pk, profile_id >profiles ix, object_key str uq, position int, moderation (pending|approved|rejected)',
      discovery_preferences: 'profile_id >profiles pk, min_age int, max_age int, max_distance_km int',
    },
    apis: ['GET /v1/profiles/me | - | profile', 'PUT /v1/profiles/me | display_name, bio, preferences | profile', 'POST /v1/profiles/me/photos | content_type | photo_id, signed_url'],
  },
  {
    id: 'discovery', context: 'Discovery', owner: /discovery/, tables: {},
    apis: ['GET /v1/candidates | cursor, limit | profiles, next_cursor'],
    cache: ['candidates:{profile_id} | profile_id list | 10 min | Prefetched deck', 'seen:{profile_id} | profile_id set | 30 d | Avoids repeats'],
  },
  {
    id: 'swipe', context: 'Swipes', owner: /swipe/, topic: /dating|tinder/,
    tables: { swipes: 'swiper_profile_id >profiles pk, target_profile_id >profiles pk ix, direction (like|pass), idempotency_key str uq, created_at ts' },
    apis: ['PUT /v1/swipes/{target_id} | direction, Idempotency-Key | recorded'],
    produces: { SwipeRecorded: 'swiper_profile_id id, target_profile_id id, direction str' },
  },
  {
    id: 'matching', context: 'Matches', owner: /matching/, topic: /dating|tinder/,
    tables: { matches: 'id id pk, low_profile_id >profiles ix, high_profile_id >profiles ix, pair_key str uq, status (active|unmatched), created_at ts' },
    produces: { MatchCreated: 'match_id id, low_profile_id id, high_profile_id id' },
  },
  {
    id: 'chat', context: 'Conversations', owner: /chat|messag(?!e (queue|broker|store))/, topic: /chat|messag|whatsapp/,
    tables: {
      conversations: 'id id pk, kind (direct|group), created_by id, created_at ts',
      conversation_members: 'conversation_id >conversations pk, member_id id pk ix, role (member|admin), joined_at ts, last_read_at ts null',
      messages: 'conversation_id >conversations pk, sent_at ts pk, message_id id pk, sender_id id, kind (text|image|file), body text null, object_key str null, deleted_at ts null',
    },
    apis: ['POST /v1/conversations | member_ids | conversation', 'GET /v1/conversations/{id}/messages | before, limit | items, next_cursor', 'WS /v1/realtime | message.send, message.read | message.new, message.delivered'],
    produces: { MessageSent: 'conversation_id id, message_id id, sender_id id, kind str' },
  },
  {
    id: 'subscription', context: 'Subscriptions', owner: /subscription/,
    tables: {
      subscription_plans: 'id id pk, code str uq, price money, currency str, period (month|year)',
      subscriptions: 'id id pk, account_id >accounts ix, plan_id >subscription_plans ix, status (trial|active|past_due|cancelled), renews_at ts null, provider_ref str uq',
    },
    apis: ['GET /v1/subscriptions/me | - | subscription', 'POST /v1/subscriptions | plan_code, Idempotency-Key | checkout_url'],
  },
  {
    id: 'catalog', context: 'Product Catalog', owner: /product|catalog service|inventory/, topic: /e-?comm|shop|store|marketplace|retail/,
    tables: {
      products: 'id id pk, sku str uq, name str, description text null, price money, currency str, status (draft|active|archived) ix, updated_at ts',
      inventory: 'product_id >products pk, warehouse str pk, on_hand int, reserved int, version int',
    },
    apis: ['GET /v1/products | q, cursor | items, next_cursor', 'GET /v1/products/{id} | - | product'],
    cache: ['product:{product_id} | name, price, status | 5 min | Cache-aside'],
  },
  {
    id: 'orders', context: 'Orders', owner: /\border|checkout|cart/, topic: /e-?comm|shop|store|marketplace|\border/,
    tables: {
      orders: 'id id pk, account_id >accounts ix, status (pending|paid|shipped|cancelled) ix, total money, currency str, idempotency_key str uq, created_at ts',
      order_items: 'order_id >orders pk, product_id >products pk, quantity int, unit_price money',
    },
    apis: ['POST /v1/orders | items, address, Idempotency-Key | order', 'GET /v1/orders/{id} | - | order'],
    produces: { OrderPlaced: 'order_id id, account_id id, total money, currency str' },
    cache: ['cart:{account_id} | product_id, quantity | 7 d | Working cart'],
  },
  {
    id: 'payments', context: 'Payments', owner: /payment|billing/, topic: /e-?comm|payment|checkout/,
    tables: { payments: 'id id pk, order_id >orders ix, provider str, provider_ref str uq, amount money, currency str, status (authorised|captured|failed|refunded), created_at ts' },
    apis: ['POST /v1/payments | order_id, Idempotency-Key | payment'],
    produces: { PaymentCaptured: 'payment_id id, order_id id, amount money, currency str' },
  },
  {
    id: 'ledger', context: 'Banking Ledger', owner: /ledger|bank|wallet/, topic: /\bbank|wallet|ledger|fintech/,
    tables: {
      ledger_accounts: 'id id pk, owner_account_id >accounts ix, kind (asset|liability), currency str, status (open|frozen|closed), opened_at ts',
      transfers: 'id id pk, idempotency_key str uq, status (pending|posted|reversed) ix, requested_by >accounts ix, created_at ts',
      ledger_entries: 'id id pk, transfer_id >transfers ix, ledger_account_id >ledger_accounts ix, direction (debit|credit), amount money, posted_at ts ix',
    },
    apis: ['POST /v1/transfers | from, to, amount, Idempotency-Key | transfer', 'GET /v1/ledger-accounts/{id}/entries | cursor | items, next_cursor'],
    produces: { TransferPosted: 'transfer_id id, amount money, currency str' },
  },
  {
    id: 'links', context: 'Short Links', owner: /short.?link|url short|redirect/, topic: /url short|short.?link/,
    tables: { links: 'code str pk, target_url text, owner_account_id >accounts ix null, expires_at ts null, created_at ts' },
    apis: ['POST /v1/links | target_url | code, short_url', 'GET /{code} | - | 302 Redirect'],
    cache: ['link:{code} | target_url | 24 h | Redirect path'],
  },
  {
    id: 'notification', context: 'Notifications', owner: /notif/, tables: {},
    apis: ['POST /internal/notifications | recipient_id, template, data | notification_id'],
  },
]

/** Events emitted by something other than a service in the list above. */
export const SOURCE_EVENTS: { source: RegExp; label: RegExp; name: string; fields: string }[] = [
  { source: /raw|upload|object/, label: /videouploaded|object commit|uploaded/, name: 'VideoUploaded', fields: 'video_id id, object_key str, size_bytes big, checksum_sha256 str' },
]

/** Which events a consumer needs, when its arrow does not name them. */
export const CONSUMES: [RegExp, string[]][] = [
  [/moderat/, ['VideoUploaded']], [/transcod/, ['ModerationDecided']], [/upload/, ['ModerationDecided', 'VideoReady']],
  [/search|index/, ['VideoReady']], [/recommend/, ['PlaybackRecorded', 'LikeCreated']],
  [/analytics|clickhouse|warehouse|olap/, ['PlaybackRecorded', 'CommentCreated', 'LikeCreated', 'SwipeRecorded', 'OrderPlaced']],
  [/notif/, ['VideoReady', 'CommentCreated', 'MatchCreated', 'MessageSent', 'OrderPlaced']], [/matching/, ['SwipeRecorded']],
  [/subscription/, ['SwipeRecorded']],
]

export const BUCKETS: [RegExp, [string, string, string][]][] = [
  [/raw|original|private/, [['originals/{video_id}/{upload_id}', 'Uploaded source video', 'Private; deleted 30 days after publishing']]],
  [/publish|transcoded|hls|dash/, [
    ['vod/{video_id}/master.m3u8', 'HLS master playlist', 'Immutable; served through the CDN'],
    ['vod/{video_id}/manifest.mpd', 'DASH manifest', 'Immutable; served through the CDN'],
    ['vod/{video_id}/{profile}/seg-{n}.m4s', 'Media segment', 'Immutable; long CDN lifetime'],
    ['thumbs/{video_id}/{size}.webp', 'Preview image', 'Public'],
  ]],
  [/.*/, [['media/{owner_id}/{object_id}', 'User-supplied file', 'Private; read through signed URLs']]],
]

export const INDEXES: [RegExp, string, string][] = [
  [/geo/, 'profiles_geo', 'profile_id keyword, location geo_point, age integer, active_at date, interests keyword'],
  [/search|elastic|meili/, 'videos', 'video_id keyword, title text, description text, channel_id keyword, channel_title text, language keyword, published_at date, view_count long'],
  [/vector|qdrant/, 'documents', 'chunk_id keyword, document_id keyword, embedding dense_vector, text text, source keyword'],
]

export const WAREHOUSE: [RegExp, Record<string, string>][] = [
  [/PlaybackRecorded/, {
    fact_playback: 'event_date Date, channel_id UUID, video_id UUID, user_id UUID, session_id UUID, position_s UInt32, buffer_ms UInt32',
    agg_video_daily: 'event_date Date, video_id UUID, views UInt64, watch_seconds UInt64, unique_viewers AggregateFunction',
  }],
  [/SwipeRecorded/, { fact_swipes: 'event_date Date, swiper_profile_id UUID, target_profile_id UUID, direction LowCardinality(String)' }],
  [/OrderPlaced/, { fact_orders: 'event_date Date, order_id UUID, account_id UUID, total Decimal(18,2), currency LowCardinality(String)' }],
  [/.*/, { fact_events: 'event_date Date, event_id UUID, event_type LowCardinality(String), actor_id UUID, payload String' }],
]
