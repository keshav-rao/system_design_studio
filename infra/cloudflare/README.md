# Cloudflare + Load Balancer Setup

1. **DNS & SSL/TLS**:
   - Proxy (`orange cloud`) your root domain and `api` subdomain in Cloudflare.
   - Set SSL/TLS encryption mode to **Full (strict)**.
2. **Edge Cache & WAF Rules**:
   - Apply the rules in `rate-limit-rules.json` so `/api/*` and `/health` bypass CDN caching while static Vite assets (`/assets/*`, `/shapes/*`) are cached at the edge.
   - Enable edge rate limiting on `/api/v1/projects/*/plan`, `/redesign`, `/ask`, and `/api/v1/auth/*`.
3. **Origin Load Balancer**:
   - Point Cloudflare origin traffic to the Nginx load balancer configured with `infra/nginx/load-balancer.conf`.
   - Nginx forwards `CF-Connecting-IP` and `X-Forwarded-For` to FastAPI, where `app/core/security.py` extracts `CF-Connecting-IP` for Redis-backed per-IP sliding-window rate limits.
