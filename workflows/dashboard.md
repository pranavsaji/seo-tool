# Dashboard Workflow

## Objective
Provide real-time SEO intelligence through a Next.js web dashboard backed by a FastAPI API server.

## Components

### FastAPI backend (`seo_tool/api/`)
- `app.py` — FastAPI factory, CORS, lifespan DB init, routes
- `deps.py` — dependency injection: config, session factory, tools, brain
- `schemas.py` — Pydantic request/response models
- `routers/sites.py` — all `GET /api/sites/*` endpoints
- `routers/tools.py` — `POST /api/tools/run`
- `routers/chat.py` — `POST /api/chat` and `GET /api/chat/stream`

### Next.js dashboard (`dashboard/`)
- App Router pages under `app/sites/[domain]/`
- API calls via `lib/api.ts` (all proxied through `/api/*` → `localhost:8000`)
- Components: `NavBar`, `ScoreCard`, `MetricCard`, `AlertBadge`

## How to Run

### 1. Start the API server
```bash
seo serve
# or: uvicorn seo_tool.api.app:create_app --factory --host 0.0.0.0 --port 8000
```

### 2. Start the dashboard
```bash
cd dashboard
npm install
npm run dev
# Opens at http://localhost:3000
```

## Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/sites` | List all onboarded sites |
| GET | `/api/sites/{domain}/profile` | Site intelligence profile |
| GET | `/api/sites/{domain}/report` | Latest weekly report |
| GET | `/api/sites/{domain}/rankings` | Recent rank snapshots |
| GET | `/api/sites/{domain}/alerts` | Monitoring alerts |
| GET | `/api/sites/{domain}/competitors` | Discovered competitors |
| GET | `/api/sites/{domain}/ai-visibility` | AI citation records |
| POST | `/api/tools/run` | Run any registered tool |
| POST | `/api/chat` | Conversational SEO assistant turn |
| GET | `/api/chat/stream` | SSE streaming chat |

## Dashboard Pages

| Route | Description |
|-------|-------------|
| `/sites` | List all tracked sites |
| `/sites/{domain}` | Overview: score, rankings summary, priority actions, alerts |
| `/sites/{domain}/rankings` | Full rankings table with position color coding |
| `/sites/{domain}/content` | Topical authority map and content actions |
| `/sites/{domain}/competitors` | Competitor comparison table |
| `/sites/{domain}/ai-visibility` | AI Overview citation stats |
| `/sites/{domain}/chat` | Conversational AI chat interface |

## Design Principles
- FastAPI layer is async-first; all DB access uses `get_session()` context manager
- Tools and brain are injected via FastAPI dependencies — never instantiated globally
- Dashboard uses Next.js server components for data fetching where possible; chat page is a client component
- API errors surface as HTTP 404 (not found) or 500 (tool failure); dashboard shows graceful empty states
- All API calls proxied via `next.config.js` rewrites so the dashboard never hardcodes the backend URL

## Adding New Dashboard Sections
1. Add a new endpoint to the appropriate router in `seo_tool/api/routers/`
2. Add the typed fetch function to `dashboard/lib/api.ts`
3. Create `dashboard/app/sites/[domain]/<section>/page.tsx`
4. Add the nav link to `dashboard/components/NavBar.tsx`
