# Restaurant Calling Agent

This workspace connects the browser Calling Agent to the Restaurant AI
Platform's shared restaurant, menu, pricing, and order data. The Calling Agent
does not read or write the platform database directly; authenticated internal
platform routes handle restaurant resolution, live menu retrieval, order
validation, and order creation.

## First-time local setup

1. Run `setup-local.bat`. It installs the platform backend and dashboard
   dependencies on D:, creates a private local service key, and uses SQLite so
   Docker/PostgreSQL are not required for this local build. Its empty menu-image
   folder is provisioned in the user profile so the platform's media permission
   check can pass without changing workspace-folder permissions.
2. Run `run.bat`. It starts the platform API, dashboard, and Calling Agent, then
   opens the voice console.

The internal route contract is in [CALLING_AGENT_API.md](CALLING_AGENT_API.md).

Open these local pages:

- Calling Agent: <http://127.0.0.1:8010>
- Restaurant order dashboard: <http://127.0.0.1:5173>
- Platform health: <http://127.0.0.1:8000/api/health>

The service key is generated into the platform `.env` file and is not printed.
That file is ignored by Git. The setup does not replace an existing configured
database or menu. If it creates a brand-new local SQLite database, it loads the
Fifth Avenue catalog already included in this platform copy (100 items and 18
deals). You can edit restaurant details and menu entries in the platform
dashboard.

The Calling Agent fetches the current available menu for each call, including
prices, size options, add-ons, descriptions, and deals. It checks prices and
availability again before placing an order. Confirmed orders appear in the
platform order list as **Phone call**. Repeated submission for the same call is
protected by an idempotency key. Menu changes during a call require a fresh
confirmation; the agent will not announce success unless the platform accepts
the order.

## Urdu voice

Urdu replies use local Meta MMS Urdu speech synthesis and Urdu-script menu
pronunciation. The model can be cached on D: with:

```powershell
.\.venv\Scripts\python.exe scripts\setup_urdu_tts.py
```

The app uses an installed device Urdu voice if local Urdu audio cannot be
loaded or played. Browser speech recognition depends on the browser and its
language support. The local MMS model is licensed CC-BY-NC-4.0, so use it only
for noncommercial evaluation unless you obtain a separate commercial license.

## Calling provider boundary

The attached project overview specifies an authenticated API to the shared
platform, but does not select or provide credentials for a telephony, speech,
or LLM vendor. The current product is therefore a browser voice demo; it does
not answer calls on a public phone network. No paid voice API is required for
the local menu and order integration. A telephony provider and its credentials
are still needed to receive real phone calls.

The `/health` response reports whether the shared platform API is reachable
and whether its private service key is configured. If it reports `degraded`,
check that both apps are using the same platform `.env` and that the platform
backend is running on port 8000.
