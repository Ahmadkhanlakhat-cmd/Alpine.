# Restaurant AI Platform — Tech Dev Inovatives

A local-first, multi-restaurant starter platform with FastAPI, PostgreSQL, React/TypeScript, and Ollama. It includes a demo customer chat, menu lookup, deterministic billing, order management, and a guarded WhatsApp Cloud API integration scaffold.

> **Status:** This is a runnable starter implementation, not a certified production system. Demo mode is the default. Live WhatsApp sending requires your own Meta app, eligible number, verified webhook, and compliance with Meta policies. Never connect your existing WhatsApp Business number until you've reviewed the official coexistence/migration options.

## Requirements
- Windows 11
- Docker Desktop with Compose
- Python 3.11+ (3.12 recommended)
- Node.js 20+
- Ollama for local AI (optional for deterministic demo fallback)
- `llama3.2:3b` pulled in Ollama (optional)

## Quick start (Windows)
1. Extract this ZIP into a normal folder, e.g. `C:\RestaurantAI`.
2. Open Command Prompt in that folder.
3. Run `setup.bat` once. It checks dependencies, creates `.env` from `.env.example`, starts PostgreSQL, creates a Python virtual environment, installs dependencies, runs migrations/schema initialization, seeds demo data, and installs frontend dependencies.
4. Provision the media directory under the account that will run the backend, as described below, then run `start.bat`.
5. Open `http://localhost:5173` (dashboard) and `http://localhost:8000/docs` (API docs).

The starter uses a simple development login-free local dashboard so you can test the vertical slice immediately. Before production, implement/enable the authentication module, secure reverse proxy, TLS, and hardened deployment. This project deliberately does **not** expose a production-ready authentication claim.

## Manual start
- Database: `docker compose up -d db`
- Backend: `cd backend`, create/activate venv, `pip install -r requirements.txt`, then `uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`
- Frontend: `cd frontend`, `npm install`, `npm run dev`

## Media storage and client migration

The backend and WhatsApp gateway should run under the same dedicated, trusted Windows account. Keep other applications and interactive users out of that account. Before the first launch with media ACL verification, stop both services and any other writers. From the project root, run this as the account that owns the media tree:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\backend\app\media_permissions.ps1 -MediaRoot .\menu-images -Mode Provision
```

This command replaces the media-tree ACLs with service-account, SYSTEM, and local Administrators access. It refuses linked entries and unsafe ancestor permissions. Keep the project on a local fixed volume in a directory whose parents cannot be replaced by other users. If ancestor verification fails, have the administrator secure the installation path before provisioning. The backend rechecks the media tree at startup and refuses to start if verification fails. Keep ASGI lifespan enabled. On POSIX systems, provision an existing media tree owned by the backend account with no group or other write permissions and with protected ancestors.

Media clients must send the dashboard token in the `Authorization: Bearer …` header. Media URLs reject query parameters, including the legacy `access_token`. The dashboard already uses bearer previews. Update external clients before deploying the change. The backend strips rejected media query strings before routing and Uvicorn access logging. If a reverse proxy logs incoming URLs, configure it to omit media query strings before logging, and treat old logs containing media tokens as credential-bearing.

## Baileys gateway identity

Stop both services before upgrading from the shared `GATEWAY_SECRET` configuration. That setting and the `X-Gateway-Secret` header are retired. Deploy the backend and gateway together. Existing WhatsApp session files stay in place.

Create a dedicated credential directory outside the media and session trees. The default is `gateway-private` at the project root. Set `GATEWAY_CREDENTIALS_FILE` in **both processes' environments** to the same path if you use a different location. On Windows, run the following once from the project root as the dedicated account that will run both services:

```powershell
New-Item -ItemType Directory -Path .\gateway-private
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\backend\app\media_permissions.ps1 -MediaRoot .\gateway-private -Mode Provision
Push-Location .\backend
.\.venv\Scripts\python.exe -m app.gateway_credentials set-control
.\.venv\Scripts\python.exe -m app.gateway_credentials set-tenant --restaurant-id <existing-shop-id>
Pop-Location
```

Replace `<existing-shop-id>` with an existing restaurant's numeric ID, then repeat `set-tenant` for each enrolled shop before starting both services. On POSIX, create the directory with mode `0700` under trusted parents and run the same Python module as the service account. The tool uses its process environment and issues random credentials directly into the protected store. Backups must have the same access restrictions as the store.

- The gateway sends each restaurant's credential to `/api/chat` in `X-Gateway-Tenant-Token`. FastAPI derives restaurant identity from that credential and checks the request's restaurant ID against it.
- FastAPI uses the separate `X-Gateway-Control-Token` for gateway session status, connect, resume, reset, disconnect, and send. The Node listener stays on loopback. Use loopback HTTP or trusted HTTPS for configured backend and gateway URLs. Configure any intermediary to omit both authentication headers from logs and diagnostics.
- Repeat `set-control` or `set-tenant` to rotate immediately. Use `revoke-control` or `revoke-tenant --restaurant-id ID` to revoke. The default lifetime is 90 days and `--days` accepts 1 through 365. CLI commands serialize updates using a persistent lock file in the protected credential directory. Leave that file in place and use the CLI for every change. No restart is needed for rotation or revocation on running services. A revoked tenant credential stops chat forwarding. The trusted backend retains control access to its enrolled session for cleanup.
- The credential directory is shared by the trusted backend, gateway, and their operators. A compromise of that account or store can expose every gateway credential. A missing, invalid, or expired control credential prevents the Node gateway from starting, and an unavailable store fails gateway requests closed. The backend dashboard remains independently authenticated.

Dashboard replies may contain up to 2,000 Unicode code points. A supplementary character counts once, while a sequence of multiple code points counts separately in both services.

### WhatsApp session storage and legacy import

Use one gateway process per installation. Its `gateway/sessions` directory must already exist, belong to the dedicated service account, and have protected ancestors. On Windows, stop the gateway and provision the directory with the same ACL script used for media:

```powershell
New-Item -ItemType Directory -Force -Path .\gateway\sessions
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\backend\app\media_permissions.ps1 -MediaRoot .\gateway\sessions -Mode Provision
```

On POSIX, use a service-owned directory with mode `0700`. Keep other applications and interactive users out of this account. The gateway and offline importer both take an exclusive writer lock in the session root. If a hard crash leaves `.gateway-session-writer` behind, verify that both programs have stopped before removing that empty lock directory. Leave the retirement and import markers in place.

Start FastAPI before the gateway. The gateway restores only sessions with saved authentication, active tenant and control credentials, and a matching restaurant in FastAPI. If the eligibility lookup fails at startup, the gateway skips that session. After FastAPI becomes available, use **Resume** or restart the gateway. Status reads remain observational.

A failed or interrupted reset or disconnect can leave a `.cleanup-<id>` marker. The gateway skips restoration of that session and refuses to reopen it. Correct the cleanup failure and retry **Reset** or **Disconnect**. The gateway removes the marker after cleanup succeeds.

**Reset** and **Disconnect** close the local socket and remove the restaurant’s local credentials and runtime files. Use WhatsApp **Linked devices** to revoke a device link at WhatsApp itself. Restaurant deletion requires a successful gateway retirement first. Retirement blocks that restaurant ID from starting again and removes the local session. If the gateway is unavailable or cleanup fails, retry deletion after fixing the gateway. If the database commit fails after retirement, retry deletion with the same restaurant ID. Keep numeric restaurant IDs unique across the lifetime of an installation, including across database restores.

The gateway does not import `gateway/auth_info_baileys` at startup. If ownership is uncertain, leave the legacy directory untouched and pair the intended shop from the dashboard. To import a known link, verify its owner and the restaurant’s ID in the dashboard, provision that tenant’s inbound credential, stop the Node gateway, and leave FastAPI available for the eligibility check. Protect the legacy directory with the same ownership and ACL rules as the session root. From `gateway`, run the following after replacing both instances of `ID` with the confirmed restaurant ID:

```powershell
node import_legacy_session.js --restaurant-id ID --confirm-ownership ID
```

The importer preserves the source. It stages the copy, records the selected owner and preparation state, and publishes only into an absent destination. Retry an interrupted import with the same confirmed ID after verifying the writer has stopped. A completed import remains consumed even if reset later clears the destination.

## Assistant providers
Normal chats use Groq. If Groq fails (quota, timeout, auth, or a bad response), the same conversation is sent to Gemini. Ollama (`llama3.2:3b` at `OLLAMA_BASE_URL`) is used only when both cloud providers fail. Prices, cart totals, and order creation stay in the backend. Set `GROQ_API_KEY`, `GEMINI_API_KEY`, and the model names in `.env`. Never commit those keys. The dashboard Settings page shows which provider last answered, without the keys.

## Demo workflow
1. Dashboard shows the demo restaurant, menu, and orders.
2. Open the **Customer Chat Demo** panel.
3. Ask `menu`, `large pizza price`, or `I want 1 large Margherita pizza`.
4. Use the checkout prompt to confirm an order. The backend calculates totals from database menu values.
5. Use Live Orders to change valid statuses.

## WhatsApp Cloud API
The integration router provides webhook verification and a signed webhook endpoint scaffold. Sending messages is disabled by default. Set `WHATSAPP_ENABLED=true` only after configuring Meta credentials and testing in a separate test environment. Complete Meta's current app setup, webhook subscription, token lifecycle, opt-in, approved template, and messaging-window requirements. Do not use unofficial WhatsApp Web automation.

## Backups
Run `backup.bat` for a timestamped PostgreSQL custom-format backup in `backups/`. `restore.bat <backup-file>` restores after an explicit confirmation. Backups may contain customer data: keep them secure and test restores.

## Tests
From project root, run `scripts\test_backend.bat`. Backend tests use an isolated SQLite database and do not send WhatsApp messages. Frontend checks: `cd frontend && npm run build`.

## Important limitations / next steps
- Authentication and production-grade authorization need to be implemented before internet exposure; this starter's API is intended for local demo use.
- Multi-tenant scoping is represented in schema and core query patterns, but this demo does not yet provide full user/role enforcement. Do not treat tenant IDs as a security boundary until authorization is added and tested.
- WhatsApp outbound messaging is intentionally not activated; implement and test with official Meta APIs before use.
- Payment processing is not included; orders are not marked paid automatically.
- Local Ollama performance depends on your RAM/GPU. Use deterministic mode if inference is slow.
- Public hosting, domain, and official WhatsApp messages may cost money.
