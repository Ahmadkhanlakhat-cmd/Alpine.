# Architecture and safety notes

- **Frontend:** React + TypeScript dashboard on port 5173.
- **API:** FastAPI on 127.0.0.1:8000. Swagger UI: `/docs`.
- **Database:** PostgreSQL 16 in Docker Compose, host port 54329. SQLite can be used for tests.
- **AI:** Ollama local API, default `llama3.2:3b`. AI text is advisory only; backend menu data and billing code are authoritative.
- **WhatsApp:** disabled by default. Webhook verification scaffolding is present; Meta payload mapping and outbound sends need implementation and end-to-end tests before production.

## Critical pre-production work
1. Implement authentication, session/token lifecycle, authorization, and staff/owner roles.
2. Add a secure tenant identity model and enforce tenant-scoped authorization in every route. Current `restaurant_id` query parameters are for local demo selection, not a security boundary.
3. Implement complete menu CRUD with audit trail.
4. Finish Meta Cloud API inbound payload mapping, message sending, templates, delivery callbacks, retries, and opt-in checks.
5. Configure local legal tax/delivery rules per tenant. Tax defaults to zero and must be configured before commercial use.
6. Use HTTPS, secrets manager, rate limiting, monitoring, retention/deletion policy, and reviewed deployment configuration.
7. Run migration, isolation, webhook, and restore tests in staging.
