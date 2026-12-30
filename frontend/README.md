# Frontend Notes

This folder contains the React frontend for MarketMetrics — an educational financial investment assistant built as a final-year Computer Science project.

Built with:

- React 19 + TypeScript
- Vite 8
- React Router 7
- Recharts 3

---

## Running the Frontend

From this folder with Node.js 24 and npm:

```bash
npm ci
npm run dev
```

The dev server starts at [http://127.0.0.1:5173](http://127.0.0.1:5173).

By default it expects a local backend at `http://127.0.0.1:8000`. To point it at another explicitly allowed backend, create or update `.env.development`:

```text
VITE_API_BASE_URL=https://marketmetrics.dev
VITE_ALLOW_REMOTE_API_IN_DEV=true
```

The remote backend must include the local Vite origin in `ADDITIONAL_FRONTEND_ORIGINS`. Using the local FastAPI backend is recommended during normal development.

---

## Building for Production

```bash
npm run build
```

The output goes to `frontend/dist`. FastAPI detects that directory at startup and serves the React app and its assets. All unmatched routes fall back to `index.html` so React Router handles client-side navigation.

---

## Environment Variables

Only `VITE_*` values belong in frontend env files. Vite bakes these into the build and they are visible in the browser. Do not put backend secrets, database URLs, Alpaca keys, Brevo keys, or JWT secrets here.

| Variable | Purpose |
|---|---|
| `VITE_API_BASE_URL` | Backend API origin |
| `VITE_ALLOW_REMOTE_API_IN_DEV` | Set `true` to allow a remote backend in local dev mode |

---

## Folder Structure

```
src/
├─ app/           Router, auth state, dashboard data loading, WebSocket orchestration, app shell
├─ components/    Reusable UI components (cards, charts, nav, alerts, search, movers)
├─ pages/         Page-level React views
├─ lib/           API helpers, formatters, chart utils, market display, preferences
└─ styles/        Page and component CSS
```

---

## Pages

**Public / guest-accessible:**

- Landing page (`/`)
- Login (`/login`)
- Signup (`/signup`)
- Forgot password (`/forgot-password`)
- Reset password (`/reset-password`, `/reset-password/:token`)
- Email verification (`/verify-email`, `/verify-email/:token`)
- Guides (`/guides`)
- Terms and privacy (`/terms`, `/privacy`)
- Search results (`/search-results/:query`)
- Instrument detail (`/instrument/:symbol`)
- Movers gainers/losers (`/movers/gainers`, `/movers/losers`)
- Forecast (`/forecast/:symbol`)
- Growth projection (`/instrument/:symbol/project`)

Guests can run forecasts and projections. Guest results are temporary and reset on reload. The client sends a token when available. An expired session prompts sign-in. Only signed-in projections save to history.

The calculation pages cancel superseded requests and pending retries. Projection edits made close together run with the latest values. Browser cancellation can leave server work running.

On HTTP 429, the client retries once after the delay in `Retry-After` (two seconds by default). If the service is still busy, select **Try again**.

**Signed-in only:**

- Dashboard (`/dashboard`)
- Tracked symbols (`/tracked-symbols`)
- Account (`/account`)
- Settings (`/settings`)
- Projection history (`/simulation-history`)

**Admin only (requires `isAdmin`):**

- User management (`/admin/users`)
- Audit logs (`/admin/audit-logs`)

---

## Dashboard Layout

The signed-in dashboard currently includes:

1. `DashboardHero` with welcome copy and risk-profile block beside `FeaturedMoverCard`.
2. `TrackedSymbolsPreview` (up to four symbols in a compact grid) beside the Random Forest insight card.
3. `DailyMoversSection` with live gainers/losers data and forecast/projection insight cards.
4. MAE and Monte Carlo insight cards between movers and alerts.
5. Compact `AlertsPanel` with stats, notification state, bulk actions, and alert previews.
6. Full-width responsible-use insight card.

---

## API Layer

`src/lib/api.ts` owns:

- API origin resolution from `VITE_API_BASE_URL` with dev safety checks.
- Token headers for authenticated requests.
- JSON parsing and `ApiError` class for HTTP errors.
- Global session-expired event dispatch on 401 responses.
- WebSocket URL and protocol builders.
- Frontend caches (featured movers, public quotes, instrument details, dashboard data) with short TTLs and in-flight deduplication.
- Fetch helpers for auth, movers, search, quotes, instruments, watchlists, alerts, simulations, forecasts, projections, history, and admin.

---

## WebSocket Alert Monitoring

`AppRouter` opens a quote WebSocket for each symbol with an active alert. It reconnects with exponential backoff on failures, deduplicates recently triggered alerts, refreshes dashboard alert and watchlist data, shows in-app toasts, and optionally uses browser notifications.

The WebSocket connections poll Alpaca every 30 seconds under the hood — they are not true exchange-level streaming connections.

---

## Styling

- Global styles: `src/App.css` and `src/index.css`.
- Page styles: `src/styles/pages/`.
- Component styles: `src/styles/components/`.
- Shared chart tooltip shell: `src/styles/components/ChartTooltip.css` (used by instrument chart, forecast, projection, and top-result chart tooltips).

---

## Testing

From `frontend/` with Node.js 24, run the locked install, unit tests, build and browser checks.

```sh
npm ci
npm run test
npm run build
npx playwright install chromium
npm run test:browser
```

Vitest covers [chart utilities](src/lib/chartUtils.test.ts) and [calculation requests](src/lib/calculations.test.ts). The [browser suite](browser/README.md) starts Vite on loopback and uses synthetic fixtures. For installed Chrome or Chromium, set `BROWSER_EXECUTABLE` to its absolute executable path and skip the Chromium download.

The [frontend workflow](../.github/workflows/frontend.yml) runs these checks on pull requests and pushes to `main`, installing Chromium with `--with-deps` on Linux. Run `npm run lint` separately. CI reports all findings and fails on fatal errors or totals above 29 errors or 13 warnings. See the [verification guide](../docs/verification.md).
