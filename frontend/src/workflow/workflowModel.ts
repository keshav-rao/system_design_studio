// Derives end-to-end App Logic Workflows (screens, decision diamonds, action steps,
// system/async events, error/retry branches, and terminal screens) from the HLD
// components, connections, schema, and project context.
import type { DiagramEdge, DiagramNode } from '../diagram/model.ts'
import type { SchemaModel } from '../schema/schemaModel.ts'

export type WorkflowNodeKind = 'screen' | 'decision' | 'action' | 'system' | 'terminal'
export type WorkflowEdgeStyle = 'solid' | 'dashed'

export interface WorkflowNode {
  id: string
  flowId: string
  label: string
  subtitle?: string
  kind: WorkflowNodeKind
  ownerNodeId?: string
  notes?: string
  proposed?: boolean
}

export interface WorkflowEdge {
  id: string
  flowId: string
  from: string
  to: string
  label?: string
  style: WorkflowEdgeStyle
}

export interface WorkflowFlow {
  id: string
  title: string
  description: string
  nodes: WorkflowNode[]
  edges: WorkflowEdge[]
}

export interface WorkflowModel {
  flows: WorkflowFlow[]
}

export const wfNodeId = (flowId: string, key: string) => `wf:${flowId}:${key}`
export const wfEdgeId = (flowId: string, key: string) => `wfe:${flowId}:${key}`

type RawNode = [key: string, label: string, kind: WorkflowNodeKind, subtitle?: string, notes?: string]
type RawEdge = [from: string, to: string, label?: string, style?: WorkflowEdgeStyle]

function compileFlow(
  id: string,
  title: string,
  description: string,
  rawNodes: RawNode[],
  rawEdges: RawEdge[],
  ownerByMatch?: (label: string, subtitle?: string) => string | undefined,
): WorkflowFlow {
  const nodes: WorkflowNode[] = rawNodes.map(([key, label, kind, subtitle, notes]) => ({
    id: wfNodeId(id, key),
    flowId: id,
    label,
    kind,
    ...(subtitle ? { subtitle } : {}),
    ...(notes ? { notes } : {}),
    ...(ownerByMatch ? { ownerNodeId: ownerByMatch(label, subtitle) } : {}),
  }))
  const valid = new Set(nodes.map(n => n.id))
  const edges: WorkflowEdge[] = rawEdges.flatMap(([from, to, label, style], idx) => {
    const src = wfNodeId(id, from)
    const dst = wfNodeId(id, to)
    if (!valid.has(src) || !valid.has(dst)) return []
    return [{
      id: wfEdgeId(id, `${from}-${to}-${idx}`),
      flowId: id,
      from: src,
      to: dst,
      ...(label ? { label } : {}),
      style: style ?? 'solid',
    }]
  })
  return { id, title, description, nodes, edges }
}

/**
 * Auth & Onboarding User Flow matching the reference flowchart pattern:
 * decision diamonds, dark screen pills, social/email branches, verification,
 * credential validation, forgot-password reset, system emails, and terminal screen.
 */
function buildAuthFlow(
  ownerByMatch: (label: string, subtitle?: string) => string | undefined,
): WorkflowFlow {
  const rawNodes: RawNode[] = [
    ['new-user', 'New User?', 'decision', undefined, 'Route visitors to registration or existing-user sign-in.'],
    ['signup-screen', 'Signup Screen', 'screen', undefined, 'Entry screen for creating a new account.'],
    ['login-screen', 'Login Screen', 'screen', undefined, 'Entry screen for authenticating an existing user.'],

    // Signup — Social OAuth branch
    ['su-google', 'With Google', 'action', undefined, 'OAuth 2.0 / OIDC sign-up with Google provider.'],
    ['su-facebook', 'With Facebook', 'action', undefined, 'OAuth 2.0 sign-up with Facebook provider.'],
    ['su-linkedin', 'With LinkedIn', 'action', undefined, 'OAuth 2.0 sign-up with LinkedIn provider.'],
    ['social-perm', 'Permission to Use\nSocial Login', 'action', 'Allow external link redirection', 'Explicit user consent screen for OAuth scopes.'],
    ['social-popup', 'Popup: Login Confirmation\nwith Social Username', 'action', undefined, 'Confirms account creation and links session token.'],

    // Signup — Registered Email branch
    ['su-email', 'With Registered Email', 'action', undefined, 'Standard email and password registration flow.'],
    [
      'reg-form',
      'Registration Form',
      'action',
      'Enter 1st name, last name, email ID,\npassword (strength & visibility),\nphone number (optional), T&C,\nnewsletter signup (optional)',
      'Client-side validation plus server-side uniqueness and password policy checks.',
    ],
    ['snack-verify', 'Snack Bar: Email\nVerification Sent', 'action', undefined, 'Immediate feedback while verification email is queued.'],
    ['sys-verify-email', 'System Email', 'system', 'Verification token email', 'Async email dispatched via notification queue / provider.'],
    ['verify-received', 'Verification\nEmail Received?', 'decision', undefined, 'Wait for user to receive the verification email link.'],
    ['resend-email', 'Resend Email', 'action', undefined, 'Rate-limited retry endpoint to resend verification token.'],
    ['inbox-verify', 'Verification Email\nto Inbox', 'system', undefined, 'User clicks signed verification link in inbox.'],
    ['signup-confirm', 'Signup Confirmation\nEmail', 'system', undefined, 'Welcome & account-activated confirmation email.'],

    // Login — methods
    ['li-email', 'With Registered Email', 'action', undefined, 'Submit email ID and password over TLS.'],
    ['li-google', 'With Google', 'action', undefined, 'Federated OAuth sign-in via Google.'],
    ['li-facebook', 'With Facebook', 'action', undefined, 'Federated OAuth sign-in via Facebook.'],
    ['li-linkedin', 'With LinkedIn', 'action', undefined, 'Federated OAuth sign-in via LinkedIn.'],
    ['li-forgot', 'Forgot Password', 'action', undefined, 'Initiate password reset flow.'],

    // Login — credential check
    ['creds-ok', 'Correct Email\nCredentials?', 'decision', undefined, 'Verify salted password hash (Argon2 / bcrypt) and MFA if enabled.'],
    ['incorrect-email', 'Incorrect Email\nor Password', 'action', undefined, 'Increment rate-limiter / lockout counter.'],
    ['error-msg', 'Error Message', 'action', 'Inline validation alert', 'Generic error message to avoid account enumeration.'],
    ['login-popup', 'Popup: Login Confirmation\nwith Username', 'action', undefined, 'Issues short-lived JWT + HttpOnly refresh cookie.'],

    // Forgot Password / Reset flow
    ['fp-action', 'Forgot Password', 'action', undefined, 'Jump to reset flow after failed login attempt.'],
    ['enter-reset-email', 'Enter Registered Email', 'action', undefined, 'Collect email address associated with the account.'],
    ['email-request', 'Email Request', 'action', undefined, 'Create time-bound single-use reset token (e.g. 15 min TTL).'],
    ['sys-reset-email', 'System Email', 'system', 'Password reset dispatch', 'Queued async dispatch to email provider.'],
    ['inbox-reset', 'Password Change\nEmail to Inbox', 'system', undefined, 'Contains signed one-time password change link.'],
    ['change-password', 'Change Password', 'action', 'Repeat enter, strength meter', 'Updates password hash and revokes existing refresh sessions.'],
    ['snack-reset', 'Snack Bar: Password\nReset Confirmation', 'action', undefined, 'Displays success feedback and redirects to login.'],
    ['sys-changed-email', 'System Email', 'system', 'Security notification', 'Alerts user that credentials were updated.'],
    ['creds-changed-mail', 'Credentials Changed\nEmail Notification', 'system', undefined, 'Audit record sent to registered email address.'],

    // Terminal
    ['last-screen', 'Last Interaction Screen', 'terminal', undefined, 'Returns user to the screen/action they originally requested.'],
  ]

  const rawEdges: RawEdge[] = [
    ['new-user', 'signup-screen', 'Yes'],
    ['new-user', 'login-screen', 'No'],

    // Signup social
    ['signup-screen', 'su-google'],
    ['signup-screen', 'su-facebook'],
    ['signup-screen', 'su-linkedin'],
    ['su-google', 'social-perm'],
    ['su-facebook', 'social-perm'],
    ['su-linkedin', 'social-perm'],
    ['social-perm', 'social-popup'],
    ['social-popup', 'last-screen'],

    // Signup email
    ['signup-screen', 'su-email'],
    ['su-email', 'reg-form'],
    ['reg-form', 'snack-verify'],
    ['reg-form', 'sys-verify-email', undefined, 'dashed'],
    ['snack-verify', 'verify-received'],
    ['sys-verify-email', 'verify-received', undefined, 'dashed'],
    ['verify-received', 'resend-email', 'No'],
    ['resend-email', 'sys-verify-email', 'Retry', 'dashed'],
    ['verify-received', 'inbox-verify', 'Yes'],
    ['inbox-verify', 'signup-confirm', undefined, 'dashed'],
    ['inbox-verify', 'login-screen', 'From Verification Link'],

    // Login methods
    ['login-screen', 'li-email'],
    ['login-screen', 'li-google'],
    ['login-screen', 'li-facebook'],
    ['login-screen', 'li-linkedin'],
    ['login-screen', 'li-forgot'],
    ['li-google', 'social-perm'],
    ['li-facebook', 'social-perm'],
    ['li-linkedin', 'social-perm'],

    // Login credential verification
    ['li-email', 'creds-ok'],
    ['creds-ok', 'login-popup', 'Yes'],
    ['creds-ok', 'fp-action', 'No · Forgot'],
    ['creds-ok', 'incorrect-email', 'No · Wrong Input'],
    ['incorrect-email', 'error-msg'],
    ['login-popup', 'last-screen'],

    // Forgot password chain
    ['li-forgot', 'enter-reset-email'],
    ['fp-action', 'enter-reset-email'],
    ['enter-reset-email', 'email-request'],
    ['email-request', 'sys-reset-email', undefined, 'dashed'],
    ['sys-reset-email', 'inbox-reset', undefined, 'dashed'],
    ['inbox-reset', 'change-password', 'From Change Password Link'],
    ['change-password', 'snack-reset'],
    ['snack-reset', 'sys-changed-email', undefined, 'dashed'],
    ['sys-changed-email', 'creds-changed-mail', undefined, 'dashed'],
    ['snack-reset', 'login-screen', 'Redirect'],
  ]

  return compileFlow(
    'auth',
    'App Login User Flow',
    'End-to-end onboarding, social OAuth, email verification, credential check, and password reset workflow.',
    rawNodes,
    rawEdges,
    ownerByMatch,
  )
}

function buildFoodDeliveryWorkflow(
  ownerByMatch: (label: string, subtitle?: string) => string | undefined,
): WorkflowFlow {
  const rawNodes: RawNode[] = [
    ['role', 'Customer / Restaurant /\nDelivery Partner?', 'decision', undefined, 'Route each actor to their core workflow.'],

    // Customer actor branch
    ['browse', 'Restaurant Discovery\nScreen', 'screen', 'Nearby geo-search & filters', 'Shows open restaurants sorted by ETA and rating (<500 ms p95).'],
    ['menu', 'Menu & Cart Screen', 'screen', 'Items, add-ons, coupons', 'Computes subtotal, taxes, and delivery fee.'],
    ['place-order', 'Place Order & Pay', 'action', 'Address + Idempotency-Key', 'Creates pending order and authorizes payment atomically.'],
    ['pay-ok', 'Payment\nAuthorized?', 'decision', undefined, 'Checks payment gateway response and signed webhook.'],
    ['pay-fail', 'Payment Error /\nRetry Prompt', 'action', 'Switch method or cancel', 'No order sent to restaurant until payment succeeds.'],

    // Restaurant actor branch
    ['rest-orders', 'Restaurant Orders\nScreen', 'screen', 'Incoming queue & kitchen status', 'Restaurant operators view new orders and prep timers.'],
    ['restaurant-accept', 'Restaurant Accepts\nOrder?', 'decision', undefined, 'Kitchen confirms capacity and preparation time.'],
    ['reject-refund', 'Reject & Auto-Refund', 'system', 'Compensating refund + alert', 'Triggers automatic refund outbox job and notifies customer.'],
    ['prep-order', 'Mark Preparing &\nReady for Pickup', 'action', 'Prep timer + handoff code', 'Publishes OrderReady event to dispatch nearby couriers.'],

    // Delivery partner actor branch
    ['partner-home', 'Delivery Partner\nScreen', 'screen', 'Online / offline toggle + map', 'Couriers toggle availability and view nearby delivery offers.'],
    ['assign-partner', 'Assign Nearby\nDelivery Partner', 'system', 'Atomic claim prevents double assign', 'Redis Geo finds online couriers; PostgreSQL enforces 1 courier per order.'],
    ['live-track', 'Live Tracking Screen', 'screen', 'Real-time GPS via WebSocket', 'Displays courier route and live ETA updates.'],
    ['pod', 'Proof of Delivery\n& Completion', 'action', 'Photo / OTP confirmation', 'Marks order delivered and triggers payout calculation.'],
    ['rate', 'Popup: Rate Restaurant\n& Delivery Partner', 'action', undefined, 'Collects ratings and closes the order journey.'],
    ['done', 'Last Interaction Screen', 'terminal', undefined, 'Order history, kitchen queue, or courier earnings screen.'],
  ]
  const rawEdges: RawEdge[] = [
    ['role', 'browse', 'Customer'],
    ['role', 'rest-orders', 'Restaurant'],
    ['role', 'partner-home', 'Delivery Partner'],

    // Customer flow
    ['browse', 'menu'],
    ['menu', 'place-order'],
    ['place-order', 'pay-ok'],
    ['pay-ok', 'pay-fail', 'No'],
    ['pay-fail', 'place-order', 'Retry'],
    ['pay-ok', 'restaurant-accept', 'Yes'],

    // Restaurant flow
    ['rest-orders', 'restaurant-accept'],
    ['restaurant-accept', 'reject-refund', 'No'],
    ['reject-refund', 'done', undefined, 'dashed'],
    ['restaurant-accept', 'prep-order', 'Yes'],
    ['prep-order', 'assign-partner', undefined, 'dashed'],

    // Delivery partner flow
    ['partner-home', 'assign-partner', 'Accept Offer'],
    ['assign-partner', 'live-track', undefined, 'dashed'],
    ['live-track', 'pod'],
    ['pod', 'rate'],
    ['rate', 'done'],
  ]
  return compileFlow(
    'food-delivery-flow',
    'Order, Dispatch & Live Delivery Flow',
    'End-to-end customer ordering, restaurant acceptance, atomic courier assignment, live GPS tracking, and proof of delivery.',
    rawNodes,
    rawEdges,
    ownerByMatch,
  )
}

function buildTicketingWorkflow(
  ownerByMatch: (label: string, subtitle?: string) => string | undefined,
): WorkflowFlow {
  const rawNodes: RawNode[] = [
    ['role', 'Customer / Staff?', 'decision', undefined, 'Route attendees to booking flow or venue staff to QR check-in.'],
    ['discover', 'Event Discovery Screen', 'screen', undefined, 'Search and filter events by city, date, category, and popularity (<300 ms).'],
    ['waiting-room', 'Virtual Waiting Room', 'system', 'On-sale spike admission queue', 'Protects booking DB during sudden concert/sports sale spikes.'],
    ['seat-map', 'Interactive Seat Map Screen', 'screen', 'Live availability via WebSocket', 'Shows available, held, and sold seats in real time.'],
    ['select-seats', 'Select Seats & Continue', 'action', 'Chosen section, row, seat IDs\n& price tier', 'Submits hold request with client idempotency key.'],
    ['seat-free', 'Seats Available\n(Atomic Check)?', 'decision', undefined, 'PostgreSQL unique constraint + transaction prevents double booking.'],
    ['seat-taken', 'Snack Bar: Seat Already\nHeld or Sold', 'action', 'Refresh map & pick other seats', 'Losing concurrent requester gets instant conflict feedback.'],
    ['seat-hold', 'Temporary Seat Hold\nCreated (TTL Timer)', 'system', 'DB unique active hold + Redis TTL', 'Locks seats for e.g. 10 min while user completes checkout.'],
    ['hold-valid', 'Within Hold\nTime Limit?', 'decision', undefined, 'If timer expires before payment, hold is released automatically.'],
    ['hold-expired', 'Hold Expired Notice', 'action', 'Release seats back to map', 'Emits SeatHoldExpired event to update other viewers.'],
    ['pay-form', 'Payment Checkout Form', 'action', 'Card / UPI / wallet\nwith Idempotency-Key', 'Initiates external payment intent safely across retries.'],
    ['pay-ok', 'Payment\nAuthorized?', 'decision', undefined, 'Checks PSP response and signed webhook callback.'],
    ['pay-failed', 'Payment Failed /\nRetry Message', 'action', 'Reconciliation handles delayed webhooks', 'Prevents double charge and allows switching payment method.'],
    ['confirm-booking', 'Confirm Booking &\nTransactional Outbox', 'system', 'ACID commit + BookingConfirmed', 'Converts SeatHold into confirmed Booking + BookingItems.'],
    ['issue-qr', 'Issue Digital\nQR-Code Tickets', 'system', 'Signed unique token per seat', 'Stores ticket assets in object storage for offline access.'],
    ['notify', 'Notification Dispatch\n(Email / SMS / Push)', 'system', 'Async retryable delivery + DLQ', 'Sends confirmation, invoice, cancellation, and refund updates.'],
    ['ticket-popup', 'Popup: Booking Confirmed\nwith QR Ticket', 'action', undefined, 'Immediate ticket display and calendar export option.'],

    // Venue entrance QR verification
    ['scan-screen', 'Venue Scanner Screen', 'screen', 'Offline-ready token cache', 'Used by venue staff at gates to validate attendee entry.'],
    ['scan-qr', 'Scan Attendee QR Code', 'action', 'Verify signature & event ID', 'Sends atomic check-in request to Ticket Service.'],
    ['qr-valid', 'Valid & Unused\nTicket?', 'decision', undefined, 'Atomic DB update (issued → scanned) blocks duplicate scans.'],
    ['entry-ok', 'Allow Entry\n(Marked Scanned)', 'action', 'Green check + seat label', 'Publishes TicketScanned for real-time attendance dashboard.'],
    ['entry-deny', 'Alert: Already Scanned\nor Invalid Ticket', 'action', 'Red alert + timestamp/gate', 'Prevents ticket sharing and duplicate admission.'],

    ['done', 'Last Interaction Screen', 'terminal', undefined, 'Ticket wallet, event summary, or live gate dashboard.'],
  ]

  const rawEdges: RawEdge[] = [
    ['role', 'discover', 'Customer'],
    ['role', 'scan-screen', 'Venue Staff'],

    // Discovery -> waiting room -> seat map
    ['discover', 'waiting-room', 'High Traffic', 'dashed'],
    ['discover', 'seat-map'],
    ['waiting-room', 'seat-map', 'Admitted'],
    ['seat-map', 'select-seats'],
    ['select-seats', 'seat-free'],
    ['seat-free', 'seat-taken', 'No'],
    ['seat-taken', 'seat-map', 'Back'],
    ['seat-free', 'seat-hold', 'Yes'],
    ['seat-hold', 'hold-valid'],
    ['hold-valid', 'hold-expired', 'No'],
    ['hold-expired', 'seat-map', 'Back'],
    ['hold-valid', 'pay-form', 'Yes'],
    ['pay-form', 'pay-ok'],
    ['pay-ok', 'pay-failed', 'No'],
    ['pay-failed', 'pay-form', 'Retry'],
    ['pay-ok', 'confirm-booking', 'Yes'],
    ['confirm-booking', 'issue-qr', undefined, 'dashed'],
    ['confirm-booking', 'notify', undefined, 'dashed'],
    ['issue-qr', 'ticket-popup'],
    ['ticket-popup', 'done'],

    // Entrance verification
    ['scan-screen', 'scan-qr'],
    ['scan-qr', 'qr-valid'],
    ['qr-valid', 'entry-ok', 'Yes'],
    ['qr-valid', 'entry-deny', 'No'],
    ['entry-ok', 'done'],
  ]

  return compileFlow(
    'ticketing-flow',
    'Seat Hold, Booking & QR Verification Flow',
    'End-to-end event discovery, waiting room, atomic seat hold, double-booking prevention, idempotent payment, QR ticket issuance, and entrance verification.',
    rawNodes,
    rawEdges,
    ownerByMatch,
  )
}

function buildVideoWorkflow(
  ownerByMatch: (label: string, subtitle?: string) => string | undefined,
): WorkflowFlow {
  const rawNodes: RawNode[] = [
    ['entry', 'Creator / Viewer?', 'decision', undefined, 'Branch between publishing a video or watching content.'],
    ['upload-screen', 'Upload Studio Screen', 'screen', undefined, 'Creator video upload interface.'],
    ['watch-screen', 'Browse / Watch Screen', 'screen', undefined, 'Viewer feed, search, and player screen.'],

    // Creator publish flow
    ['select-file', 'Select Video File', 'action', 'Title, description, tags,\nthumbnail, visibility', 'Client checks size/codec before requesting upload ticket.'],
    ['presign', 'Request Presigned URL', 'action', 'Scoped PUT ticket (short TTL)', 'Uploads bypass app servers directly to private raw storage.'],
    ['upload-raw', 'Direct Upload to\nPrivate Bucket', 'system', 'Chunked multipart upload', 'Resumable upload with progress bar and checksum check.'],
    ['valid-media', 'Valid Format &\nModeration OK?', 'decision', undefined, 'Automated virus scan, codec check, and policy moderation.'],
    ['reject-notice', 'Rejection Notice', 'action', 'Policy reason + appeal link', 'Creator can edit metadata or re-upload fixed file.'],
    ['transcode', 'Transcode & Package', 'system', 'HLS / DASH adaptive bitrates', 'Async worker queue produces 360p–4K renditions + thumbnails.'],
    ['publish-mail', 'System Email /\nPush Notification', 'system', 'Video ready & live alert', 'Notifies creator and subscribed followers.'],
    ['publish-popup', 'Popup: Video Published\nwith Share Link', 'action', undefined, 'Displays live URL and analytics shortcut.'],

    // Viewer playback flow
    ['select-video', 'Select Video', 'action', 'Search / feed / deep link', 'Sends playback session request to API gateway.'],
    ['entitled', 'Authorized &\nAvailable?', 'decision', undefined, 'Checks region, age gate, subscription tier, and DRM license.'],
    ['paywall', 'Access Denied /\nUpgrade Prompt', 'action', 'Plan options or geo notice', 'Offers sign-in, subscription upgrade, or go back.'],
    ['issue-manifest', 'Issue Signed CDN\nManifest URL', 'action', 'Short-lived HLS token', 'CDN serves cached segments close to viewer.'],
    ['player-active', 'Player Active Screen', 'screen', 'Adaptive streaming + captions', 'Emits watch-progress heartbeats asynchronously.'],
    ['analytics-ev', 'Analytics & Recs Event', 'system', 'Async view/like ingestion', 'Updates watch history, metrics, and feed ranking.'],

    ['done', 'Last Interaction Screen', 'terminal', undefined, 'Playback session or creator dashboard ready.'],
  ]

  const rawEdges: RawEdge[] = [
    ['entry', 'upload-screen', 'Creator'],
    ['entry', 'watch-screen', 'Viewer'],

    ['upload-screen', 'select-file'],
    ['select-file', 'presign'],
    ['presign', 'upload-raw'],
    ['upload-raw', 'valid-media', undefined, 'dashed'],
    ['valid-media', 'reject-notice', 'No'],
    ['reject-notice', 'upload-screen', 'Re-upload'],
    ['valid-media', 'transcode', 'Yes'],
    ['transcode', 'publish-mail', undefined, 'dashed'],
    ['transcode', 'publish-popup'],
    ['publish-popup', 'done'],

    ['watch-screen', 'select-video'],
    ['select-video', 'entitled'],
    ['entitled', 'paywall', 'No'],
    ['paywall', 'watch-screen', 'Back'],
    ['entitled', 'issue-manifest', 'Yes'],
    ['issue-manifest', 'player-active'],
    ['player-active', 'analytics-ev', undefined, 'dashed'],
    ['player-active', 'done'],
  ]

  return compileFlow(
    'video-flow',
    'Video Upload & Playback Flow',
    'End-to-end creator upload, moderation, transcoding, authorized playback, and analytics workflow.',
    rawNodes,
    rawEdges,
    ownerByMatch,
  )
}

function buildEcommerceWorkflow(
  ownerByMatch: (label: string, subtitle?: string) => string | undefined,
): WorkflowFlow {
  const rawNodes: RawNode[] = [
    ['catalog', 'Product Catalog Screen', 'screen', undefined, 'Browse, search, and filter products.'],
    ['cart', 'Add to Cart & Review', 'action', 'Quantity, promo code,\nshipping estimate', 'Validates SKU availability and displays subtotal.'],
    ['signed-in', 'Signed In?', 'decision', undefined, 'Allow guest checkout or redirect to login screen.'],
    ['auth-prompt', 'Login / Guest Email\nScreen', 'screen', undefined, 'Authenticates account or captures receipt email.'],
    ['checkout', 'Checkout Form', 'action', 'Shipping address, delivery\nslot, payment method', 'Client submits order with idempotency key.'],
    ['stock-ok', 'Inventory\nAvailable?', 'decision', undefined, 'Optimistic/transactional stock reservation check.'],
    ['out-of-stock', 'Snack Bar: Item\nOut of Stock', 'action', 'Suggest alternatives / waitlist', 'Allows removing item or updating quantity.'],
    ['pay-ok', 'Payment\nAuthorized?', 'decision', undefined, 'External gateway authorization (card / UPI / wallet).'],
    ['pay-error', 'Payment Error\nMessage', 'action', 'Retry or switch method', 'Releases temporary inventory reservation after retries.'],
    ['confirm-sys', 'System Event:\nOrder Confirmed', 'system', 'Outbox event + invoice PDF', 'Updates ledger, decrements inventory, starts fulfillment.'],
    ['order-email', 'Order Confirmation\nEmail & SMS', 'system', undefined, 'Sends receipt and tracking link asynchronously.'],
    ['tracking', 'Order Confirmation\n& Tracking Screen', 'terminal', undefined, 'Live fulfillment status and invoice download.'],
  ]

  const rawEdges: RawEdge[] = [
    ['catalog', 'cart'],
    ['cart', 'signed-in'],
    ['signed-in', 'auth-prompt', 'No'],
    ['signed-in', 'checkout', 'Yes'],
    ['auth-prompt', 'checkout', 'Continue'],
    ['checkout', 'stock-ok'],
    ['stock-ok', 'out-of-stock', 'No'],
    ['out-of-stock', 'cart', 'Update Cart'],
    ['stock-ok', 'pay-ok', 'Yes'],
    ['pay-ok', 'pay-error', 'No'],
    ['pay-error', 'checkout', 'Retry'],
    ['pay-ok', 'confirm-sys', 'Yes'],
    ['confirm-sys', 'order-email', undefined, 'dashed'],
    ['confirm-sys', 'tracking'],
  ]

  return compileFlow(
    'checkout-flow',
    'Order & Checkout User Flow',
    'End-to-end browsing, cart, stock reservation, payment authorization, error recovery, and order confirmation.',
    rawNodes,
    rawEdges,
    ownerByMatch,
  )
}

function buildSocialWorkflow(
  ownerByMatch: (label: string, subtitle?: string) => string | undefined,
): WorkflowFlow {
  const rawNodes: RawNode[] = [
    ['discover', 'Discovery Feed Screen', 'screen', undefined, 'Shows ranked nearby profiles or posts.'],
    ['interact', 'Swipe / Like / Pass', 'action', 'Geo-radius & preferences', 'Records action idempotently with timestamp.'],
    ['mutual', 'Mutual Match?', 'decision', undefined, 'Checks reverse-like index with unique pair constraint.'],
    ['keep-browsing', 'Load Next Candidate', 'action', 'Refill cached deck', 'Async prefetch keeps swiping low-latency.'],
    ['match-event', 'System Event:\nMatchCreated', 'system', 'Event broker fan-out', 'Notifies chat and push notification consumers.'],
    ['match-popup', 'Popup: It’s a Match!', 'action', 'Send opener or keep swiping', 'Offers immediate deep link into conversation.'],
    ['push', 'Push Notification\n(FCM / APNs)', 'system', undefined, 'Alerts the other user if offline.'],
    ['chat', 'Conversation Screen', 'screen', 'WebSocket live messaging', 'Persists messages before delivery acknowledgement.'],
    ['last', 'Last Interaction Screen', 'terminal', undefined, 'Active chat thread or discovery screen.'],
  ]

  const rawEdges: RawEdge[] = [
    ['discover', 'interact'],
    ['interact', 'mutual'],
    ['mutual', 'keep-browsing', 'No'],
    ['keep-browsing', 'discover'],
    ['mutual', 'match-event', 'Yes', 'dashed'],
    ['match-event', 'match-popup'],
    ['match-event', 'push', undefined, 'dashed'],
    ['match-popup', 'chat', 'Open Chat'],
    ['match-popup', 'discover', 'Later'],
    ['chat', 'last'],
  ]

  return compileFlow(
    'social-flow',
    'Discovery, Match & Chat Flow',
    'End-to-end candidate discovery, mutual-match decision, real-time messaging, and push notification flow.',
    rawNodes,
    rawEdges,
    ownerByMatch,
  )
}

function buildMessagingWorkflow(
  ownerByMatch: (label: string, subtitle?: string) => string | undefined,
): WorkflowFlow {
  const rawNodes: RawNode[] = [
    ['inbox', 'Conversations Screen', 'screen', undefined, 'Lists threads, unread counts, and presence.'],
    ['compose', 'Compose Message', 'action', 'Text, media attachment,\nreply/reaction', 'Generates client message ID for deduplication.'],
    ['send-ok', 'Persisted to\nMessage Store?', 'decision', undefined, 'Durable write happens before sending ack to client.'],
    ['retry-bar', 'Snack Bar: Send Failed\n(Tap to Retry)', 'action', 'Queued offline locally', 'Retries safely using client message ID.'],
    ['online', 'Recipient\nOnline?', 'decision', undefined, 'Checks WebSocket gateway presence registry.'],
    ['ws-push', 'Deliver via WebSocket', 'system', 'Real-time fan-out', 'Updates recipient UI and triggers delivery tick.'],
    ['push-notif', 'Queue Push Notification', 'system', 'FCM / APNs fallback', 'Alerts offline recipient without message loss.'],
    ['receipt', 'Read / Delivery Receipt', 'action', undefined, 'Marks thread read across synced devices.'],
    ['active-chat', 'Last Interaction Screen', 'terminal', undefined, 'Updated conversation thread.'],
  ]

  const rawEdges: RawEdge[] = [
    ['inbox', 'compose'],
    ['compose', 'send-ok'],
    ['send-ok', 'retry-bar', 'No'],
    ['retry-bar', 'compose', 'Retry'],
    ['send-ok', 'online', 'Yes'],
    ['online', 'ws-push', 'Yes', 'dashed'],
    ['online', 'push-notif', 'No', 'dashed'],
    ['ws-push', 'receipt'],
    ['push-notif', 'receipt', undefined, 'dashed'],
    ['receipt', 'active-chat'],
  ]

  return compileFlow(
    'messaging-flow',
    'Messaging & Delivery Flow',
    'End-to-end compose, durable write, offline retry, presence check, live delivery, and read receipts.',
    rawNodes,
    rawEdges,
    ownerByMatch,
  )
}

function buildFintechWorkflow(
  ownerByMatch: (label: string, subtitle?: string) => string | undefined,
): WorkflowFlow {
  const rawNodes: RawNode[] = [
    ['home', 'Wallet / Account Screen', 'screen', undefined, 'Displays balance and recent transactions.'],
    ['transfer-form', 'Transfer Form', 'action', 'Recipient, amount, note,\nidempotency key', 'Prevents duplicate transfers on retries.'],
    ['balance-ok', 'Balance & Risk\nCheck Passed?', 'decision', undefined, 'Verifies available balance, daily limit, and fraud score.'],
    ['risk-review', 'Pending Review /\nDecline Notice', 'action', 'Step-up MFA or support link', 'Blocks suspicious or insufficient-funds transfers.'],
    ['ledger', 'Double-Entry Ledger\nTransaction', 'system', 'Atomic ACID debit + credit', 'Guarantees balanced entries and audit log.'],
    ['notify', 'System Email &\nSMS Receipt', 'system', 'Async confirmation alert', 'Sent via notification worker queue.'],
    ['popup', 'Popup: Transfer\nConfirmation', 'action', 'Reference ID & timestamp', 'User can share receipt or return to wallet.'],
    ['done', 'Last Interaction Screen', 'terminal', undefined, 'Updated wallet summary screen.'],
  ]

  const rawEdges: RawEdge[] = [
    ['home', 'transfer-form'],
    ['transfer-form', 'balance-ok'],
    ['balance-ok', 'risk-review', 'No'],
    ['risk-review', 'home', 'Cancel'],
    ['balance-ok', 'ledger', 'Yes'],
    ['ledger', 'notify', undefined, 'dashed'],
    ['ledger', 'popup'],
    ['popup', 'done'],
  ]

  return compileFlow(
    'fintech-flow',
    'Payment & Ledger Transfer Flow',
    'End-to-end transfer initiation, risk/balance gating, ACID double-entry settlement, and confirmation receipt.',
    rawNodes,
    rawEdges,
    ownerByMatch,
  )
}

function buildGenericCoreWorkflow(
  title: string,
  nodes: DiagramNode[],
  ownerByMatch: (label: string, subtitle?: string) => string | undefined,
): WorkflowFlow {
  const appSvc = nodes.find(n => ['application', 'compute'].includes(n.layer ?? '') || /service|api|app/i.test(n.slug))
  const svcName = appSvc?.label || 'Core Action'
  const hasQueue = nodes.some(n => n.layer === 'async' || /kafka|rabbit|sqs|queue|worker/i.test(`${n.slug} ${n.label ?? ''}`))
  const hasCache = nodes.some(n => /redis|memcache|cache/i.test(`${n.slug} ${n.label ?? ''}`))
  const shortTitle = title.replace(/\s*(architecture|system|platform)\s*$/i, '').trim() || 'App'

  const rawNodes: RawNode[] = [
    ['home', 'Home / Dashboard Screen', 'screen', undefined, `Main entry screen for ${shortTitle}.`],
    ['action', `Initiate ${svcName}`, 'action', 'Collect inputs & validate\nclient-side constraints', 'Dispatches request through API gateway with auth token.'],
    ['valid', 'Request Valid &\nAuthorized?', 'decision', undefined, 'Checks schema validity, permissions, and rate limits.'],
    ['err', 'Error Message', 'action', 'Inline hint & retry action', 'Returns structured validation error without side effects.'],
    ...(hasCache
      ? [['cache-hit', 'Cached Result\nAvailable?', 'decision', undefined, 'Read-through / cache-aside lookup before querying primary DB.'] as RawNode]
      : []),
    ['persist', 'Persist State &\nBusiness Logic', 'action', 'Atomic DB transaction', 'Writes authoritative record with idempotency protection.'],
    ...(hasQueue
      ? [['async-ev', 'System Event:\nAsync Job Queue', 'system', 'Notifications, indexing & analytics', 'Processed independently behind message broker.'] as RawNode]
      : [['notify', 'System Email /\nNotification', 'system', 'Async confirmation event', 'Keeps the user informed after state change.'] as RawNode]),
    ['confirm', 'Popup: Action\nConfirmation', 'action', 'Summary & next steps', 'Immediate visual confirmation of completed request.'],
    ['done', 'Last Interaction Screen', 'terminal', undefined, 'Returns user to updated workspace view.'],
  ]

  const rawEdges: RawEdge[] = [
    ['home', 'action'],
    ['action', 'valid'],
    ['valid', 'err', 'No'],
    ['err', 'action', 'Fix & Retry'],
    ...(hasCache
      ? [
          ['valid', 'cache-hit', 'Yes'] as RawEdge,
          ['cache-hit', 'confirm', 'Hit'] as RawEdge,
          ['cache-hit', 'persist', 'Miss'] as RawEdge,
        ]
      : [['valid', 'persist', 'Yes'] as RawEdge]),
    ...(hasQueue
      ? [['persist', 'async-ev', undefined, 'dashed'] as RawEdge]
      : [['persist', 'notify', undefined, 'dashed'] as RawEdge]),
    ['persist', 'confirm'],
    ['confirm', 'done'],
  ]

  return compileFlow(
    'core-flow',
    `${shortTitle} Core User Flow`,
    'End-to-end user action, validation, error recovery, persistence, async side effects, and confirmation.',
    rawNodes,
    rawEdges,
    ownerByMatch,
  )
}

export function buildWorkflowModel(
  nodes: DiagramNode[],
  _edges: DiagramEdge[],
  _schema?: SchemaModel,
  { context = '' }: { context?: string } = {},
): WorkflowModel {
  const hay = `${context} ${nodes.map(n => `${n.slug} ${n.label ?? ''}`).join(' ')}`.toLowerCase()
  const ownerByMatch = (label: string, subtitle?: string) => {
    const text = `${label} ${subtitle ?? ''}`.toLowerCase()
    const pick = (re: RegExp) => nodes.find(n => re.test(`${n.slug} ${n.label ?? ''} ${n.category}`))?.id
    if (/email|notification|push|sms/i.test(text)) return pick(/notif|email|mail|fcm|apns|ses|sns/)
    if (/login|signup|oauth|password|credential|verification/i.test(text)) return pick(/auth|identity|oauth|user/)
    if (/ticket|\bqr\b|venue|seat|booking/i.test(text)) return pick(/ticket|booking|venue|event/)
    if (/upload|transcod|video|player|playback/i.test(text)) return pick(/upload|transcod|video|media|playback|cdn/)
    if (/payment|ledger|transfer|checkout/i.test(text)) return pick(/payment|order|ledger|billing|checkout/)
    if (/websocket|chat|message/i.test(text)) return pick(/chat|websocket|message/)
    if (/event|queue|async/i.test(text)) return pick(/kafka|rabbit|sqs|queue|broker/)
    return nodes.find(n => ['application', 'compute'].includes(n.layer ?? ''))?.id
  }

  const flows: WorkflowFlow[] = [buildAuthFlow(ownerByMatch)]

  if (/\b(foodfleet|food\s+delivery|restaurant|delivery\s+partner|swiggy|doordash|ubereats|zomato)\b/i.test(hay)) {
    flows.push(buildFoodDeliveryWorkflow(ownerByMatch))
  } else if (/\b(seatflow|ticket(?:s|ing)?|event\s+booking|seat\s+(?:reserv\w*|hold|map|inventor\w*)|venue|double[- ]?book\w*)\b/i.test(hay)) {
    flows.push(buildTicketingWorkflow(ownerByMatch))
  } else if (/\b(youtube|netflix|video\s+(?:streaming|platform|upload)|transcod\w*|hls|mpeg[- ]?dash)\b/i.test(hay)) {
    flows.push(buildVideoWorkflow(ownerByMatch))
  } else if (/ecommerce|e-commerce|shop|cart|checkout|catalog|order|retail/i.test(hay)) {
    flows.push(buildEcommerceWorkflow(ownerByMatch))
  } else if (/dating|tinder|swipe|match/i.test(hay)) {
    flows.push(buildSocialWorkflow(ownerByMatch))
  } else if (/whatsapp|slack|messenger|messaging|\bchat\b/i.test(hay)) {
    flows.push(buildMessagingWorkflow(ownerByMatch))
  } else if (/bank|fintech|payment|wallet|ledger|transfer|stripe/i.test(hay)) {
    flows.push(buildFintechWorkflow(ownerByMatch))
  } else if (nodes.length > 0) {
    flows.push(buildGenericCoreWorkflow(context || 'App', nodes, ownerByMatch))
  }

  return { flows }
}
