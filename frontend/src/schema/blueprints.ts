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
    id: 'search', context: 'Search', owner: /search service|search api|search\s*&\s*discovery/, tables: {},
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
    id: 'discovery', context: 'Discovery', owner: /^(?!.*search)\s*.*discovery\s+service\b/, topic: /dating|tinder/, tables: {},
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
    id: 'users', context: 'Users & Addresses', owner: /\buser\s+service\b/, topic: /foodfleet|food delivery/,
    tables: {
      user_profiles: 'id id pk, account_id >accounts uq, full_name str, phone str null, created_at ts',
      addresses: 'id id pk, account_id >accounts ix, label str, street text, city str, latitude float, longitude float',
    },
    apis: ['GET /v1/users/me | - | profile', 'PATCH /v1/users/me | full_name, phone | profile', 'POST /v1/users/me/addresses | label, street, lat, lng | address'],
  },
  {
    id: 'restaurants', context: 'Restaurants', owner: /\brestaurant\b(?!.*menu)/, topic: /foodfleet|food delivery|swiggy|doordash|ubereats|zomato/,
    tables: {
      restaurants: 'id id pk, owner_account_id >accounts ix, name str, cuisine str, latitude float, longitude float, status (open|closed|suspended) ix, created_at ts',
    },
    apis: ['GET /v1/restaurants | lat, lng, q, cursor | items, next_cursor', 'PATCH /v1/restaurants/{id} | name, hours, status | restaurant'],
    produces: { RestaurantUpdated: 'restaurant_id id, status str' },
  },
  {
    id: 'menus', context: 'Menus', owner: /\bmenu\b/, topic: /foodfleet|food delivery|swiggy|doordash|ubereats|zomato/,
    tables: {
      menu_items: 'id id pk, restaurant_id >restaurants ix, name str, category str, price money, currency str, available bool ix, updated_at ts',
    },
    apis: ['GET /v1/restaurants/{id}/menu | - | items', 'POST /v1/restaurants/{id}/menu-items | name, price, category | menu_item', 'PATCH /v1/menu-items/{id} | price, available | menu_item'],
    cache: ['restaurant:{id}:menu | menu_item list | 5 min | Hot menu cache'],
  },
  {
    id: 'carts', context: 'Carts', owner: /\bcart\b/, topic: /foodfleet|food delivery|e-?comm/,
    tables: {
      carts: 'id id pk, customer_id >accounts uq, restaurant_id >restaurants null ix, items json, coupon_code str null, updated_at ts',
    },
    apis: ['GET /v1/cart | - | cart', 'POST /v1/cart/items | item_id, quantity | cart', 'POST /v1/cart/coupons | coupon_code | cart, discount'],
    cache: ['cart:{customer_id} | items, coupon_code | 7 d | Active working cart'],
  },
  {
    id: 'delivery', context: 'Delivery & Tracking', owner: /delivery|dispatch|tracking/, topic: /foodfleet|food delivery|delivery partner|proof of delivery/,
    tables: {
      delivery_partners: 'id id pk, account_id >accounts uq, vehicle_type str, online bool ix, latitude float, longitude float, updated_at ts',
      deliveries: 'id id pk, order_id >orders uq, partner_id >delivery_partners null ix, status (pending|assigned|picked_up|delivered|cancelled) ix, pod_image_key str null, assigned_at ts null, delivered_at ts null',
    },
    apis: ['POST /v1/deliveries/{id}/claim | partner_id | delivery', 'POST /v1/tracking/location | delivery_id, lat, lng | 202 Accepted'],
    produces: { DeliveryAssigned: 'delivery_id id, order_id id, partner_id id', OrderDelivered: 'delivery_id id, order_id id, delivered_at ts' },
  },
  {
    id: 'reviews', context: 'Reviews & Ratings', owner: /\breview|\brating/, topic: /foodfleet|food delivery/,
    tables: {
      reviews: 'id id pk, order_id >orders uq, author_account_id >accounts ix, rating int, comment text null, created_at ts',
    },
    apis: ['POST /v1/orders/{id}/review | rating, comment | review', 'GET /v1/restaurants/{id}/reviews | cursor | items, next_cursor'],
  },
  {
    id: 'disputes', context: 'Admin & Disputes', owner: /\bdispute|\badmin\b/, topic: /foodfleet|food delivery/,
    tables: {
      disputes: 'id id pk, order_id >orders ix, reason text, status (open|investigating|resolved|refunded) ix, resolution text null, created_at ts',
    },
    apis: ['GET /v1/admin/disputes | status, cursor | items, next_cursor', 'POST /v1/admin/disputes/{id}/resolve | resolution, refund | dispute', 'POST /v1/admin/restaurants/{id}/moderate | action, reason | restaurant'],
  },
  {
    id: 'catalog', context: 'Product Catalog', owner: /\bproduct\b|catalog service|\bsku\b|product.?inventory/, topic: /e-?comm|shop|store|marketplace|retail/,
    tables: {
      products: 'id id pk, sku str uq, name str, description text null, price money, currency str, status (draft|active|archived) ix, updated_at ts',
      inventory: 'product_id >products pk, warehouse str pk, on_hand int, reserved int, version int',
    },
    apis: ['GET /v1/products | q, cursor | items, next_cursor', 'GET /v1/products/{id} | - | product'],
    cache: ['product:{product_id} | name, price, status | 5 min | Cache-aside'],
  },
  {
    id: 'orders', context: 'Orders', owner: /\border\s+service\b|\borders\b|checkout/, topic: /e-?comm|shop|store|marketplace|\border|foodfleet|food delivery/,
    tables: {
      orders: 'id id pk, account_id >accounts ix, status (pending|paid|accepted|preparing|picked_up|delivered|cancelled) ix, total money, currency str, idempotency_key str uq, created_at ts',
      order_items: 'order_id >orders pk, item_id id pk, quantity int, unit_price money',
    },
    apis: ['POST /v1/orders | items, address, Idempotency-Key | order', 'GET /v1/orders/{id} | - | order', 'POST /v1/orders/{id}/cancel | reason | order, refund_status'],
    produces: { OrderPlaced: 'order_id id, account_id id, total money, currency str' },
  },
  {
    id: 'event_catalog', context: 'Events & Organizers', owner: /event management|event service|organizer/, topic: /seatflow|ticketing|ticket booking|event booking/,
    tables: {
      organizers: 'id id pk, account_id >accounts uq, display_name str, payout_ref str null, status (active|suspended), created_at ts',
      events: 'id id pk, organizer_id >organizers ix, venue_id >venues ix, title str, category str, starts_at ts ix, status (draft|published|sold_out|cancelled) ix, created_at ts',
    },
    apis: ['GET /v1/events | city, category, date, cursor | items, next_cursor', 'POST /v1/events | title, venue_id, starts_at, categories | event', 'POST /v1/events/{id}/publish | - | event'],
    produces: { EventPublished: 'event_id id, venue_id id, title str, starts_at ts' },
    cache: ['event:{event_id}:meta | title, venue_id, starts_at, status | 5 min | Read-through event metadata'],
  },
  {
    id: 'venue_inventory', context: 'Venues & Seats', owner: /venue|seat inventory/, topic: /seatflow|ticketing|ticket booking|venue/,
    tables: {
      venues: 'id id pk, name str, city str, capacity int, seating_map_key str null, created_at ts',
      venue_sections: 'id id pk, venue_id >venues ix, name str, price_tier str, base_price money',
      seats: 'id id pk, venue_id >venues ix, section_id >venue_sections ix, row_label str, seat_number str, status (active|blocked)',
    },
    apis: ['GET /v1/venues/{id}/seats | - | sections, seats', 'GET /v1/events/{id}/seat-map | - | sections, seat_statuses'],
    cache: ['event:{event_id}:seats | seat_id->status map | 30 s | Live availability hint; DB authoritative'],
  },
  {
    id: 'bookings', context: 'Bookings & Holds', owner: /booking|reservation|seat hold/, topic: /seatflow|ticketing|ticket booking|seat reservation/,
    tables: {
      seat_holds: 'id id pk, event_id >events ix, seat_id >seats ix, account_id >accounts ix, status (active|expired|converted|released) ix, expires_at ts ix',
      bookings: 'id id pk, account_id >accounts ix, event_id >events ix, status (pending|seat_held|payment_pending|confirmed|failed|expired|cancelled|refunded) ix, total money, currency str, idempotency_key str uq, created_at ts',
      booking_items: 'booking_id >bookings pk, seat_id >seats pk, event_id >events ix, unit_price money',
    },
    apis: ['POST /v1/seat-holds | event_id, seat_ids, Idempotency-Key | hold_id, expires_at', 'POST /v1/bookings | hold_id, Idempotency-Key | booking', 'POST /v1/bookings/{id}/cancel | reason | booking, refund_status'],
    produces: { SeatHeld: 'hold_id id, event_id id, seat_ids json, expires_at ts', BookingConfirmed: 'booking_id id, event_id id, account_id id, total money' },
  },
  {
    id: 'ticketing', context: 'Digital Tickets', owner: /ticket|\bqr\b/, topic: /seatflow|ticketing|ticket booking|qr/,
    tables: {
      tickets: 'id id pk, booking_id >bookings ix, event_id >events ix, seat_id >seats ix, qr_token_hash str uq, status (issued|scanned|cancelled) ix, scanned_at ts null',
      ticket_scans: 'id id pk, ticket_id >tickets ix, gate_id str, scanned_by >accounts ix, result (admitted|duplicate_rejected|invalid) ix, scanned_at ts',
      refunds: 'id id pk, booking_id >bookings ix, payment_id >payments ix, amount money, reason text null, status (pending|completed|failed) ix, created_at ts',
    },
    apis: ['GET /v1/tickets/{id} | - | ticket, qr_code', 'POST /v1/tickets/verify | qr_token, gate_id | valid, status, seat_label'],
    produces: { TicketScanned: 'ticket_id id, event_id id, gate_id str, scanned_at ts', RefundIssued: 'refund_id id, booking_id id, amount money' },
  },
  {
    id: 'payments', context: 'Payments', owner: /payment|billing/, topic: /e-?comm|payment|checkout|ticket|booking|seatflow/,
    tables: { payments: 'id id pk, booking_id >bookings null ix, order_id >orders null ix, provider str, provider_ref str uq, amount money, currency str, status (authorised|captured|failed|refunded), idempotency_key str uq, created_at ts' },
    apis: ['POST /v1/payments | booking_id, Idempotency-Key | payment', 'POST /v1/payments/webhook | provider_event, signature | 200 OK'],
    produces: { PaymentCaptured: 'payment_id id, booking_id id, amount money, currency str' },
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
  [/recommend/, ['PlaybackRecorded', 'LikeCreated']],
  [/analytics|clickhouse|warehouse|olap/, ['PlaybackRecorded', 'CommentCreated', 'LikeCreated', 'SwipeRecorded', 'OrderPlaced', 'BookingConfirmed', 'TicketScanned']],
  [/notif/, ['VideoReady', 'CommentCreated', 'MatchCreated', 'MessageSent', 'OrderPlaced', 'BookingConfirmed', 'RefundIssued']], [/matching/, ['SwipeRecorded']],
  [/ticket|\bqr\b/, ['BookingConfirmed']],
  [/search|index/, ['VideoReady', 'EventPublished']],
  [/subscription/, ['SwipeRecorded']],
]

export const BUCKETS: [RegExp, [string, string, string][]][] = [
  [/event.*asset|ticket.*asset|poster/, [['events/{event_id}/poster.webp', 'Event poster & venue floorplan', 'Public CDN cached'], ['tickets/{booking_id}/{ticket_id}.pdf', 'Generated digital QR ticket PDF', 'Private; read through signed URLs']]],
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
  [/restaurant|menu|geo.*menu/, 'restaurants', 'restaurant_id keyword, name text, cuisine keyword, location geo_point, rating float, open boolean'],
  [/event/, 'events', 'event_id keyword, title text, category keyword, city keyword, venue_name text, starts_at date, min_price float, popularity_score float'],
  [/geo/, 'profiles_geo', 'profile_id keyword, location geo_point, age integer, active_at date, interests keyword'],
  [/search|elastic|meili/, 'videos', 'video_id keyword, title text, description text, channel_id keyword, channel_title text, language keyword, published_at date, view_count long'],
  [/vector|qdrant/, 'documents', 'chunk_id keyword, document_id keyword, embedding dense_vector, text text, source keyword'],
]

export const WAREHOUSE: [RegExp, Record<string, string>][] = [
  [/BookingConfirmed|TicketScanned/, {
    fact_ticket_sales: 'event_date Date, event_id UUID, booking_id UUID, seat_count UInt16, revenue Decimal(18,2), currency LowCardinality(String)',
    agg_event_attendance: 'event_date Date, event_id UUID, tickets_issued UInt64, tickets_scanned UInt64',
  }],
  [/PlaybackRecorded/, {
    fact_playback: 'event_date Date, channel_id UUID, video_id UUID, user_id UUID, session_id UUID, position_s UInt32, buffer_ms UInt32',
    agg_video_daily: 'event_date Date, video_id UUID, views UInt64, watch_seconds UInt64, unique_viewers AggregateFunction',
  }],
  [/SwipeRecorded/, { fact_swipes: 'event_date Date, swiper_profile_id UUID, target_profile_id UUID, direction LowCardinality(String)' }],
  [/OrderPlaced/, { fact_orders: 'event_date Date, order_id UUID, account_id UUID, total Decimal(18,2), currency LowCardinality(String)' }],
  [/.*/, { fact_events: 'event_date Date, event_id UUID, event_type LowCardinality(String), actor_id UUID, payload String' }],
]
