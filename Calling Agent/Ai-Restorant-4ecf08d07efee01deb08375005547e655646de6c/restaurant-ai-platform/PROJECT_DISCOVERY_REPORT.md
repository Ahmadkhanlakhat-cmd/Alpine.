# Restaurant AI Platform — Project Discovery & Technical Audit

**Repository path:** `C:\restaurant-ai-platform`  
**Audit date:** 2026-11-19  
**Audit mode:** Read-only code inspection (no application behavior changed).  
**Deliverable:** This document only was created as requested; no other files were modified.

---

## Executive summary

The Restaurant AI Platform is a **local-first, Windows-oriented, multi-restaurant ordering stack** aimed at quick-service restaurants (especially Pakistan: PKR, Roman Urdu/English, `03` mobile validation). Customers order via **WhatsApp** (unofficial Baileys gateway) or a **dashboard chat demo**. Restaurants use a **React dashboard** for menu, photos, orders, conversations, WhatsApp linking, and reports. A **FastAPI backend** owns billing, carts, orders, and a hybrid **LLM + rules** ordering brain. **PostgreSQL** (Docker) is the primary store; **SQLite** is used for automated tests.

The README still describes a “login-free” dashboard and Meta Cloud API as the WhatsApp path, but the **implemented product** uses **access-code login**, a **Baileys gateway**, and a **Groq → Gemini → Ollama** AI fallback chain. Documentation and code are **not fully aligned**.

---

## 1. Project overview

### What the platform does

- Links each restaurant’s WhatsApp number to a shared bot that takes orders in natural language.
- Sends menu photos, interactive polls (size, flavor, delivery vs pickup, confirm), and bilingual replies.
- Computes totals from database menu prices (not from LLM output).
- Saves orders to PostgreSQL; optionally prints bills on Windows and auto-confirms on successful print.
- Provides a web dashboard for kitchen staff and a super-admin view to onboard shops.

### Main purpose and target customers

- **Purpose:** Replace or augment phone/WhatsApp order-taking with an AI-assisted cashier bound to real menu data.
- **Target customers (inferred from code, not billing):** Independent restaurants / small chains in Pakistan operating pickup and delivery; operators comfortable running Docker + local services on Windows.

### Intended business model

- **Not implemented in code.** No subscriptions, payments, or tenant billing tables exist.
- README positions the repo as a **starter / prototype**, not certified production SaaS.

### Main user types and permissions

| Role | How identified | Permissions (verified in `auth.py` / routes) |
|------|----------------|-----------------------------------------------|
| **Super admin** | Access code → HMAC session token, `role=super` | List/create/delete restaurants (`/api/admin/restaurants`), no shop-scoped `restaurant_id` lock on all routes |
| **Shop staff** | Restaurant access code → `role=shop`, `restaurant_id` set | CRUD menu/deals/photos, orders, conversations, WhatsApp connect/resume/reset/disconnect for **own** shop only (`require_shop`, `assert_shop_restaurant`) |
| **Gateway** | Header `X-Gateway-Secret` | May call `POST /api/chat` without user session (`read_session_or_gateway`) |
| **Customer** | WhatsApp phone JID / `customer_key` | No login; interacts only via chat |
| **Anonymous** | — | Health endpoint only without auth |

Sessions: bearer token, 14-day TTL, no refresh token, stored in browser `sessionStorage`.

### Customer ordering workflow (WhatsApp → order)

1. Customer messages the restaurant’s linked WhatsApp number.
2. `gateway/gateway.js` receives the message → `POST /api/chat` with `restaurant_id`, `customer_key` (phone), message text, gateway secret.
3. Backend loads/creates `Conversation` (messages + JSON cart).
4. **Agent mode** (`AGENT_MODE=primary`): LLM returns structured plan (reply, items, menu/deals photos, confirm, handoff, fulfillment, address, phone) via `run_agent_turn` + read-only tools.
5. **Rules engine** (`cart.py`): parses items, typos, Urdu quantities, polls, checkout, PK mobile validation, merges cart.
6. Optional polls sent back; gateway delivers text, images, or native WhatsApp polls; poll votes decrypted and fed back as synthetic user text.
7. On confirm: order persisted `pending`, cart cleared; background thread prints bill; status → `confirmed` if print succeeds.
8. Staff may confirm/cancel from dashboard; staff can reply or toggle handoff on conversations.

### Restaurant management workflow

1. Super admin logs in → creates restaurant (name + access code, default category “Menu”).
2. Shop logs in with restaurant code → configures name, address, phone, delivery fee, passkey.
3. Manages categories, menu items (sizes via UI; add-ons in DB but **not** in dashboard forms), deals, menu photos.
4. WhatsApp tab: connect (QR), resume, reset, disconnect; status polled from gateway.
5. Monitors Live Orders (8s poll + sound on new orders), Conversations, Reports summary.
6. Optional: dashboard “Customer Chat Demo” using `customer_key=dashboard-demo-customer` (no outbound WhatsApp).

---

## 2. Complete technology stack

| Layer | Technology | Version / notes (from repo) |
|-------|------------|-------------------------------|
| Backend | Python, FastAPI, Uvicorn | `fastapi==0.115.12`, `uvicorn[standard]==0.34.0` |
| ORM | SQLAlchemy 2.x | `2.0.39`; no Alembic — `ensure_schema()` ALTERs |
| DB (prod path) | PostgreSQL 16 Alpine | Docker host port `54329` |
| DB (tests) | SQLite | `DATABASE_URL=sqlite:///./test_restaurant_ai.db` in `test_backend.bat` |
| Driver | psycopg 3 | `psycopg[binary]==3.2.13` |
| Validation | Pydantic v2 | via FastAPI models in `schemas.py` |
| HTTP client | httpx | AI providers, gateway client |
| Frontend | React, TypeScript, Vite | `package.json` pins `"latest"` for react/vite/ts (lockfile: e.g. `@babel/runtime` 7.29.10) |
| UI icons | lucide-react | `^0.468.0` |
| Charts | recharts | Declared in `package.json` — **not imported in `App.tsx` (unused)** |
| WhatsApp | `@whiskeysockets/baileys` | `^7.0.0-rc14` in `gateway/package.json` |
| AI primary | Groq API | OpenAI-compatible chat completions |
| AI secondary | Google Gemini | `generativelanguage.googleapis.com` |
| AI fallback | Ollama local | `/api/chat`, default model `llama3.2:3b` |
| Auth | Custom HMAC tokens + SHA-256 hashed access codes | `auth.py` |
| Real-time | None | Polling only (frontend `setInterval` 8s / 0.8–2.5s) |
| WebSockets | **Not present** | |
| Job queue | **Not present** | Daemon thread for printing only |
| Deployment | Windows batch scripts + Docker Compose (db only) | No K8s/Terraform |
| Meta WhatsApp Cloud | Scaffold webhooks | `WHATSAPP_ENABLED`; POST handler does not process payloads |

**Python runtime on disk:** `.pyc` filenames suggest **Python 3.14** in local venv (environment-specific).

---

## 3. Complete folder structure

Generated directories exist but are omitted from the tree below: `backend/.venv/`, `frontend/node_modules/`, `gateway/node_modules/`, `**/__pycache__/`, `.pytest_cache/`, build artifacts.

```
restaurant-ai-platform/
├── .env.example          # Template for all configuration keys (no secrets in audit)
├── .env                  # Local secrets (not documented here)
├── docker-compose.yml    # PostgreSQL service only
├── setup.bat / start.bat / stop.bat / backup.bat / restore.bat / check_environment.bat / install-autostart.bat
├── README.md             # Quick start (partially outdated vs implementation)
├── PROJECT_DISCOVERY_REPORT.md   # This file
├── docs/
│   ├── ARCHITECTURE.md
│   ├── OPERATIONS.md
│   └── WHATSAPP_SETUP.md   # Meta Cloud API focus; actual path is Baileys gateway
├── scripts/
│   └── test_backend.bat  # pytest with SQLite
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py         # Monolithic API + chat orchestration (~1.8k lines)
│   │   ├── agent.py        # LLM agent prompt, tools, plan parsing
│   │   ├── ai_provider.py  # Groq/Gemini/Ollama chain, health metrics
│   │   ├── cart.py         # Rule-based NLU, polls, checkout (~1.3k lines)
│   │   ├── auth.py
│   │   ├── config.py
│   │   ├── db.py
│   │   ├── models.py
│   │   ├── schemas.py
│   │   ├── services.py     # Pricing, menu_aware_chat fallback
│   │   ├── seed.py         # Demo Pizza Kitchen seed
│   │   ├── photos.py
│   │   ├── gateway_client.py
│   │   └── fifth_avenue_menu.py  # Large demo menu + image paths; optional DB apply
│   ├── scripts/
│   │   └── run_agent_message_suite.py
│   └── tests/              # pytest + manual live scripts
├── frontend/
│   ├── index.html
│   ├── vite.config.ts
│   └── src/
│       ├── App.tsx         # Entire SPA (~1.1k lines)
│       ├── main.tsx
│       └── styles.css
├── gateway/
│   ├── gateway.js          # Baileys multi-session + HTTP control plane
│   ├── sessions/           # Per-restaurant auth + poll-store (runtime data)
│   └── auth_info_baileys/  # Legacy auth migration source
├── menu-images/            # Per-restaurant uploaded menu JPEG/PNG
└── backups/                # pg_dump output + manual code snapshot `pre-ai-providers-*`
```

### Dependency highlights

- **`main.py`** depends on almost all backend modules; central coupling point.
- **`gateway.js`** depends only on backend `/api/chat` and `/send` path via HTTP.
- **`frontend/App.tsx`** calls backend REST directly (hardcoded `API = http://127.0.0.1:8000`).

---

## 4. Backend architecture

### Middleware

- `CORSMiddleware`: **`allow_origins=["*"]`** with `allow_credentials=True` (misconfiguration risk; ignores `settings.cors_origins`).

### Authentication flow

1. `POST /api/auth/login` with `{ "code": "..." }`.
2. Super code compared to `SUPER_ACCESS_CODE` (hashed); shop codes compared to `restaurants.access_code_hash`.
3. Returns `{ token, role, restaurant? }` where token is `role:restaurantId:issuedAt:hmacSig`.
4. Protected routes: `Authorization: Bearer <token>` or gateway secret for chat.

### API routes (verified in `main.py`)

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| GET | `/api/health` | None | DB ping, demo/whatsapp flags |
| POST | `/api/auth/login` | None | Access code login |
| GET | `/api/auth/me` | Bearer | Session info |
| GET | `/api/restaurants` | Super | List shops |
| POST | `/api/admin/restaurants` | Super | Create shop |
| DELETE | `/api/admin/restaurants/{id}` | Super | Delete shop (min 1 remains) |
| GET | `/api/admin/whatsapp/status` | Shop+ | Gateway status → sync DB fields |
| POST | `/api/admin/whatsapp/resume` | Shop+ | Resume session |
| POST | `/api/admin/whatsapp/connect` | Shop+ | QR pairing |
| POST | `/api/admin/whatsapp/reset` | Shop+ | Clear session |
| POST | `/api/admin/whatsapp/disconnect` | Shop+ | Logout |
| GET | `/api/admin/photos` | Shop | List menu photos |
| POST | `/api/admin/photos` | Shop | Upload photo |
| PATCH | `/api/admin/photos/{filename}` | Shop | Caption |
| DELETE | `/api/admin/photos/{filename}` | Shop | Delete |
| PATCH | `/api/admin/restaurant` | Shop | Shop profile / code |
| POST | `/api/admin/restaurant/passkey` | Shop | Change passkey |
| GET | `/api/admin/ai-status` | Shop | AI provider health snapshot |
| GET | `/api/menu` | Shop | Public menu for shop |
| POST | `/api/admin/categories` | Shop | Add category |
| POST | `/api/admin/menu` | Shop | Add item |
| PATCH | `/api/admin/menu/{item_id}` | Shop | Update item |
| DELETE | `/api/admin/menu/{item_id}` | Shop | Soft-disable (`available=false`) |
| POST | `/api/admin/deals` | Shop | Create deal |
| DELETE | `/api/admin/deals/{deal_id}` | Shop | Delete deal |
| GET | `/api/orders` | Shop | List orders |
| POST | `/api/orders` | Shop | Manual order create |
| PATCH | `/api/orders/{order_id}/status` | Shop | Status transition |
| POST | `/api/chat` | Shop or Gateway | Customer/agent chat turn |
| GET | `/api/conversations` | Shop | List conversations |
| POST | `/api/conversations/{id}/reply` | Shop | Staff reply → WhatsApp |
| PATCH | `/api/conversations/{id}/handoff` | Shop | Bot on/off |
| GET | `/api/reports/summary` | Shop | Aggregate counts |
| GET | `/webhooks/whatsapp` | None* | Meta verify (*503 if disabled) |
| POST | `/webhooks/whatsapp` | None* | Accept body only |
| GET | `/media/{restaurant_id}/{filename}` | Bearer | Menu image file |

### Request/response structures

- Defined in `schemas.py` (Pydantic). Chat responses are ad-hoc dicts: `reply`, `poll`, `images`, `handoff`, `messages`, `conversation_id`.

### Business logic layers

| Module | Responsibility |
|--------|----------------|
| `cart.py` | Deterministic parsing, polls, merge cart, checkout |
| `agent.py` | LLM plan + read-only tools |
| `ai_provider.py` | Provider routing, retries, cooldowns, token counters |
| `services.py` | `calculate_line`, `menu_aware_chat` fallback text |
| `photos.py` | File storage under `menu-images/{id}/` |
| `gateway_client.py` | Sync HTTP to gateway :8001 |
| `main.py` | Route handlers, order print, WhatsApp reply delivery |

### Error handling

- FastAPI `HTTPException` for 4xx/5xx.
- Many AI/gateway failures log via `print()` and degrade to rules or generic messages.
- No structured application logging framework.

### Background tasks

- `threading.Thread` for bill print after order (`await_order_print`, 8s join).
- Gateway `setTimeout` for reconnect backoff.
- No Celery/RQ/APScheduler.

### External integrations

- Groq, Gemini, Ollama (outbound HTTPS).
- Baileys WhatsApp Web protocol (gateway).
- Windows printing via PowerShell `Out-Printer`.
- Meta webhook stub (inbound not mapped).

---

## 5. Frontend architecture

### Routing

- **Single-page application**, no React Router.
- State machine: `LoginScreen` → `SuperAdmin` OR `KitchenBoard`.
- `KitchenBoard` uses `page` state string: Overview, Live Orders, Menu, Photos, WhatsApp, Deals, Conversations, Reports, Settings.

### State management

- React `useState` / `useEffect` / `useMemo` only.
- Session in `sessionStorage` key `rap-session`.

### API communication

- `fetch()` to hardcoded `http://127.0.0.1:8000` with `Authorization: Bearer`.
- Polls: orders/summary every **8s**; WhatsApp status **2500ms** (800ms when pairing).

### Functional pages vs placeholders

| Section | Status |
|---------|--------|
| Login | **Functional** |
| Super admin CRUD | **Functional** |
| Overview / metrics | **Functional** (summary API) |
| Live Orders | **Functional** (confirm/cancel) |
| Menu / categories | **Functional** (sizes UI; add-ons read-only from API) |
| Photos | **Functional** |
| WhatsApp | **Functional** (QR display) |
| Deals | **Functional** |
| Conversations + chat demo | **Functional** |
| Reports | **Functional** (simple totals; recharts not used) |
| Settings + AI status | **Functional** (`/api/admin/ai-status`) |

### Responsive design

- `styles.css` includes `@media (max-width: 1000px)` layout adjustments — **partial** mobile support; optimized for desktop kitchen use.

---

## 6. WhatsApp integration (Baileys)

### Session initialization

- `gateway.js`: `sessions` Map keyed by `restaurant_id`.
- `useMultiFileAuthState` under `gateway/sessions/{id}/auth/`.
- On HTTP server start: `restoreAllSessions()` for saved creds.

### QR authentication

- `connect` / `beginPairing` sets status `pairing`, exposes `qr_data_url` (base64 PNG) via `/status`.
- Post-scan handling for WhatsApp disconnect code 515 via `reopenAfterScan`.

### Incoming messages

- `messages.upsert`: ignores groups and `fromMe`.
- Text from conversation, extended text, captions, button/list responses.
- Poll vote updates via `pollUpdateMessage` and `messages.update` with decryption.

### Outgoing

- `sendBotReply`: text, native polls (≤12 options), menu images from backend `images` array.
- Staff/backend `gateway_send` → `POST /send`.

### Reconnection

- Exponential backoff up to 12 attempts, max 60s delay.
- Conflict detection: same WhatsApp JID cannot serve two restaurants.

### Order creation path

- **Fully wired:** message → `/api/chat` → order on confirm → optional WhatsApp confirmation text via `deliver_customer_text`.

### Gaps / incomplete

| Item | Status |
|------|--------|
| Official Meta Cloud API inbound/outbound | **Stub only** |
| Webhook signature verification on POST | **Not implemented** |
| `WebhookEvent` table | **Never written** |
| Media messages (voice/image-only orders) | **Ignored** if no text |
| README warning against Baileys | **Contradicts actual gateway** |

### Reliability concerns (verified)

- Unofficial protocol → ban risk.
- Poll encryption depends on `messageSecret` persistence in `poll-store.json`.
- Gateway must stay running; no cloud failover.

---

## 7. AI system

### Providers and configuration

| Env var (names only) | Role |
|----------------------|------|
| `AI_PRIMARY_PROVIDER` | Default `groq` |
| `AI_SECONDARY_PROVIDER` | Default `gemini` |
| `AI_LAST_FALLBACK_PROVIDER` | Default `ollama` |
| `AI_FALLBACK_ENABLED` | Default true |
| `GROQ_API_KEY`, `GROQ_MODEL` | Cloud primary |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Cloud secondary |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | Local fallback |
| `AGENT_MODE` | `primary` enables agent; `off` disables |

Ollama is always “configured” in code (`_configured` returns true for ollama) — fallback may hit unreachable local URL.

### Models (defaults from `config.py`)

- Groq: `openai/gpt-oss-120b`
- Gemini: `gemini-3.5-flash`
- Ollama: `llama3.2:3b`

### Prompt construction

- **Agent:** `AGENT_SYSTEM` + JSON `CONTEXT_JSON` (menu slice, cart, recent chat, previous order).
- **Read tools:** `search_menu`, `get_item`, `list_deals`, `get_cart`, `get_previous_order`, `delivery_info` — read-only, executed in-process.
- **Fallback chat:** `menu_aware_chat` in `services.py` for unknown/off-menu paths.

### Language support

- No separate language-detection library.
- Prompts explicitly target Roman Urdu, Urdu, and English; `cart.py` encodes Urdu numerals and phrases.
- Bilingual test artifacts (`bilingual_customer_results.txt`) claim 336/336 passes on a prior run — **not re-executed in this audit**.

### Intent / ordering

- **Intent:** LLM JSON plan + rule overrides (greetings, menu keywords, order status, handoff).
- **Order extraction:** `order_phrase` / `order_phrases` from agent → `parse_order_phrases_from_agent` → `parse_order_request`.
- **Confirmation:** Poll + keyword patterns; fulfillment/address/phone gates.

### Fallback chain (`ai_provider.run_turn`)

1. Try providers in order (skip blank API keys, skip cooldown).
2. Retry 408/5xx once; 429 triggers exponential provider cooldown (up to 600s).
3. Tool-call loop up to 3 rounds (Groq/Gemini tools).
4. On total failure: `outcome=unavailable` → rules/`menu_aware_chat` in `main.py`.

### Token / cost management

- In-memory daily counters in `HEALTH` (`prompt_tokens`, `completion_tokens`, per-provider stats).
- Exposed via `/api/admin/ai-status`; **no billing integration**, resets at UTC day boundary.

### End-to-end AI workflow (WhatsApp message → reply)

```
Customer text
  → gateway handleIncoming
  → POST /api/chat
  → load Conversation + MENU_CACHE
  → [optional] run_agent_turn → run_turn(Groq→Gemini→Ollama) → AgentPlan
  → apply plan (menu images, handoff, price align, order phrases)
  → else cart.py branches (polls, parse, checkout)
  → save messages + cart; return {reply, poll?, images?}
  → gateway sendBotReply (text/poll/images)
```

---

## 8. Database audit

### Tables (`models.py`)

#### `restaurants`
- PK `id`; unique `slug`.
- Fields: name, currency, timezone, phone, address, `delivery_fee`, `is_demo`, `access_code_hash`, `menu_photos` (JSON), `whatsapp_status`, `whatsapp_phone`, `whatsapp_jid`, `created_at`.
- **Tenant root.**

#### `categories`
- FK `restaurant_id` CASCADE; unique (`restaurant_id`, `name`).

#### `menu_items`
- FK `restaurant_id`, `category_id`.
- `price`, `sizes` JSON, `addons` JSON, `available`.

#### `deals`
- FK `restaurant_id`; `items_snapshot` JSON.

#### `orders`
- FK `restaurant_id`; unique `order_number`.
- `items_snapshot` JSON, money fields, `status`, `whatsapp_key`, fulfillment, address.

#### `conversations`
- FK `restaurant_id`; unique per `customer_key` (enforced in app logic, **no DB unique constraint**).
- `messages` JSON, `cart` JSON, `handoff`.

#### `webhook_events`
- `provider_event_id` unique — **unused in application code**.

### Indexes (explicit)

- Several FK columns `index=True`; `orders.status`, `order_number` indexed.

### Migrations

- `Base.metadata.create_all` on startup + `ensure_schema()` additive ALTERs.
- **No versioned migrations.**

### Tenant isolation

- Data scoped by `restaurant_id` in queries.
- Authorization enforced in API for shop role; super may pass any `restaurant_id`.
- **Not** row-level security in PostgreSQL.

### Customer data model

- No `customers` table; identity = `customer_key` string (phone) on conversations/orders.

---

## 9. Features and completion status

| Feature | Status | Relevant files | Remaining work |
|---------|--------|----------------|----------------|
| Authentication (access codes) | **Complete** (basic) | `auth.py`, `main.py` | Rate limit, lockout, password policy |
| Restaurant registration | **Complete** (super admin) | `main.py`, `App.tsx` | Self-service signup, email verify |
| Restaurant management | **Partial** | `main.py`, `App.tsx` | Tax, hours, staff users |
| Menu management | **Partial** | `main.py`, `App.tsx` | Add-ons UI, bulk import |
| WhatsApp connection (Baileys) | **Complete** (prototype) | `gateway.js`, `gateway_client.py` | Official API option, monitoring |
| AI ordering | **Complete** (hybrid) | `agent.py`, `cart.py`, `ai_provider.py` | Regression harness auth, eval metrics |
| Multilingual support | **Partial** | `cart.py`, prompts | Explicit lang detect, Urdu script |
| Order processing | **Complete** | `main.py`, `services.py` | Payment, richer statuses |
| Kitchen dashboard | **Complete** | `App.tsx` | Multi-station, KDS |
| Order status updates | **Partial** | `VALID_TRANSITIONS` | preparing/ready/delivery workflow |
| Customer management | **Partial** | `conversations` | CRM, opt-in, block list |
| Notifications | **Partial** | sound on new order | SMS, push, WA templates |
| Analytics | **Partial** | `/api/reports/summary` | Time series, exports |
| Subscription / billing | **Missing** | — | Entire SaaS layer |
| Multi-tenancy | **Partial** | `restaurant_id` | Strong isolation, RLS, billing |
| Settings | **Partial** | Settings page | Env-based secrets UI |
| Meta Cloud WhatsApp | **Stub** | `webhooks/whatsapp` | Full Graph API |
| Bill printing | **Complete** (Windows) | `main.py` | Cross-platform, PDF |
| Tax | **Missing** | `orders.tax` always 0 | Configurable rules |
| Payments | **Missing** | README | PSP integration |

---

## 10. Testing and code quality

### Backend tests

| File | Type | Notes |
|------|------|-------|
| `test_core.py` | pytest (~51 tests) | SQLite, mocked auth/gateway patterns |
| `test_ai_providers.py` | pytest (9 tests) | Mocked HTTP for provider chain |
| `test_agent_edge_messages.py` | pytest | Agent edge cases |
| `bilingual_customer_test.py` | Live HTTP script | Requires running server + auth |
| `confusing_customer_test.py` | Live HTTP script | Same |
| `live_system_test.py` | **Script executed at import** | Breaks pytest collection; expects live API |

**Collection (this audit):** `82 tests collected, 1 error` — error from `live_system_test.py` importing and hitting network.

### Frontend tests

- **None** in project source.

### Coverage

- **Not measured** in repo; no `coverage.py` config.

### Linting / formatting

- **No** project-level ESLint, Prettier, Ruff, or Black config in repo root.

### Type checking

- Frontend: `tsc -b` in build script only.
- Backend: untyped in places; no mypy config.

### Security weaknesses (verified)

- Default/example secrets in `.env.example` comments and `config.py` defaults.
- CORS `*`.
- Short shared access codes; no brute-force protection.
- Baileys violates WhatsApp ToS.
- Customer message content sent to cloud LLMs when keys configured.
- Meta webhook POST does not validate signatures or persist events.

### Performance notes

- In-memory `MENU_CACHE` / `DEALS_CACHE` (reloaded on menu mutations).
- Large monolithic `main.py` and `cart.py` — maintenance risk.
- Chat path may invoke multiple LLM round-trips (tools).

### Technical debt

- README vs implementation drift.
- Unused `recharts` dependency.
- `WebhookEvent` dead model.
- Legacy order statuses in UI labels but trimmed workflow.

---

## 11. Configuration and deployment

### Environment variables (names from `.env.example` + code)

`APP_NAME`, `APP_ENV`, `API_HOST`, `API_PORT`, `DATABASE_URL`, `CORS_ORIGINS`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `AGENT_MODE`, `AI_PRIMARY_PROVIDER`, `AI_SECONDARY_PROVIDER`, `AI_LAST_FALLBACK_PROVIDER`, `AI_FALLBACK_ENABLED`, `GROQ_API_KEY`, `GROQ_MODEL`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `DEMO_MODE`, `WHATSAPP_ENABLED`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, `AUTH_SECRET`, `SUPER_ACCESS_CODE`, `GATEWAY_SECRET`.

**Also used in code but absent from `.env.example`:** `GATEWAY_URL`, `BILL_PRINTER_NAME`.

### Docker

- Single service `db`; backend/frontend/gateway run on host Windows processes.

### Startup

- `setup.bat`: deps, venv, npm, seed, compose up.
- `start.bat`: db + three new console windows (backend, frontend, gateway).

### Production deployment

- **Not defined.** Docs assume localhost, HTTP, manual batch files.

### Database initialization

- `seed.py` creates demo restaurant if missing.
- `fifth_avenue_menu.apply_fifth_avenue_menu` available when module run as `__main__` — **not** called from `setup.bat` automatically.

### Logging / monitoring

- `print()` statements; gateway `pino` logger; no centralized logs, metrics, or APM.

---

## 12. Git and development history

**Status: not a Git repository** — `git` commands fail with “not a git repository”. Branch, commits, and uncommitted changes **cannot be reported**.

**Local artifact:** `backups/pre-ai-providers-20261107/` suggests a manual snapshot before AI provider work; not wired into runtime.

---

## 13. Problems and missing features

### Verified problems

1. **`live_system_test.py` breaks pytest collection** (module-level HTTP on import).
2. **Live chat tests** likely fail without bearer/gateway auth on `/api/chat` (auth added after tests written).
3. **README claims login-free dashboard** — false; access codes required.
4. **README emphasizes Meta Cloud API** — production WhatsApp path in repo is **Baileys**.
5. **Meta webhook POST** accepts JSON and returns `accepted` without processing.
6. **`CORS_ORIGINS` env ignored** — middleware uses `*`.
7. **recharts** dependency unused.
8. **Confusing customer test** documented 1 failure: “THANK YOU SO MUCH” parsed as food.
9. **Docker required** for default `DATABASE_URL`; startup fails if Docker daemon down.

### Potential risks (not fully re-tested this audit)

- WhatsApp account ban under load.
- LLM hallucination mitigated but not impossible for non-price text.
- Race conditions on concurrent cart updates (single-threaded SQLite tests only).

---

## 14. Recommended development roadmap

### Phase 1 — Stability and critical fixes

| Tasks | Dependencies | Acceptance criteria |
|-------|--------------|---------------------|
| Fix pytest collection (`live_system_test` behind `if __name__`) | None | `pytest backend/tests` collects cleanly |
| Update live tests to use gateway secret or test token | Auth module | Scripts pass against local stack |
| Align README with Baileys + login + AI providers | None | Docs match code |
| Tighten CORS to `settings.cors_origins` | Env config | Only listed origins allowed |
| Rotate default secrets in deployment guide | Ops doc | No default codes in prod checklist |

### Phase 2 — Core restaurant functionality

| Tasks | Dependencies | Acceptance criteria |
|-------|--------------|---------------------|
| Add-ons editor in dashboard | Menu API | CRUD add-ons end-to-end |
| Tax / service charge rules | Orders model | Correct totals in API |
| Richer order statuses + kitchen workflow | Frontend orders UI | Status pipeline documented and tested |

### Phase 3 — WhatsApp reliability

| Tasks | Dependencies | Acceptance criteria |
|-------|--------------|---------------------|
| Health monitoring + alerts for gateway | Logging | Dashboard shows disconnect reasons |
| Official Meta API path (optional parallel) | Meta app | Inbound message → `/api/chat` |
| Media message handling (images) | Gateway | OCR or human handoff |

### Phase 4 — AI ordering intelligence

| Tasks | Dependencies | Acceptance criteria |
|-------|--------------|---------------------|
| Golden-file regression suite with auth | Phase 1 | CI runs without live keys |
| Reduce “thanks” false positives | cart.py | Confusing test 100% |
| Token budget caps per shop | ai_provider | Hard stop + user message |

### Phase 5 — Restaurant and kitchen experience

| Tasks | Dependencies | Acceptance criteria |
|-------|--------------|---------------------|
| Use charts in Reports or drop recharts | Frontend | Bundle size / UX justified |
| Configurable API base URL | Frontend build | Not hardcoded 127.0.0.1 |
| Multiple staff roles | Auth model | Permissions tested |

### Phase 6 — SaaS multi-tenancy and subscriptions

| Tasks | Dependencies | Acceptance criteria |
|-------|--------------|---------------------|
| Organizations, plans, billing tables | Product design | Stripe integration |
| Per-tenant secrets and AI quotas | Phase 4 | Isolated usage accounting |

### Phase 7 — Production readiness

| Tasks | Dependencies | Acceptance criteria |
|-------|--------------|---------------------|
| HTTPS reverse proxy, secrets manager | Infra | Security review passed |
| Alembic migrations | DB | Reproducible schema upgrades |
| Observability (structured logs, metrics) | All services | On-call runbook |

---

## 15. Important paths quick reference

| Path | Why it matters |
|------|----------------|
| `backend/app/main.py` | All HTTP routes and chat state machine |
| `backend/app/cart.py` | Deterministic ordering rules |
| `backend/app/agent.py` + `ai_provider.py` | LLM plans and provider failover |
| `gateway/gateway.js` | WhatsApp sessions and polls |
| `frontend/src/App.tsx` | Entire dashboard UX |
| `backend/app/auth.py` | Sessions and tenant checks |
| `docker-compose.yml` | PostgreSQL |
| `start.bat` | Local orchestration |
| `.env.example` | Configuration contract |

---

*End of report.*