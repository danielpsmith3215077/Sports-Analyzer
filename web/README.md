# Sports Analyzer — marketing site

Next.js static export deployed to Vercel as **sportsanalyzer-web**.

## Billing (Paddle)

Individual / Enterprise checkout uses **Paddle Billing**:

1. Prefer **Paddle.js overlay** when `NEXT_PUBLIC_PADDLE_CLIENT_TOKEN` + price IDs are set.
2. Fallback: `POST` to Render API `/checkout/individual|enterprise` (hosted checkout URL).
3. Licenses are provisioned by `POST /webhook/paddle` on `transaction.completed`.

### Vercel env vars

| Variable | Example |
|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | `https://sportsanalyzer-api.onrender.com` |
| `NEXT_PUBLIC_DASHBOARD_URL` | `https://sportsanalyzer-dashboard.onrender.com` |
| `NEXT_PUBLIC_SITE_URL` | `https://sportsanalyzer-web.vercel.app` |
| `NEXT_PUBLIC_PADDLE_CLIENT_TOKEN` | Paddle client-side token |
| `NEXT_PUBLIC_PADDLE_ENVIRONMENT` | `sandbox` or `production` |
| `NEXT_PUBLIC_PADDLE_PRICE_ID_INDIVIDUAL` | `pri_...` |
| `NEXT_PUBLIC_PADDLE_PRICE_ID_ENTERPRISE` | `pri_...` |

### Local

```bash
npm install
cp .env.example .env.local
npm run dev
```
