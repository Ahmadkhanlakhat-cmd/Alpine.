# Calling Agent service API

The Calling Agent uses this private service-to-service API on the Restaurant AI
Platform backend. It never connects to the platform database itself. These
routes are intentionally omitted from the public OpenAPI page and are
documented here for the two local services.

## Authentication

Every route requires the `X-Voice-Agent-Key` header. Both processes use the
same `VOICE_AGENT_API_KEY` value from the platform `.env`; the Calling Agent
reads that ignored file automatically. The local setup script generates a
random key if one is missing and never prints its value.

The platform resolves the tenant from the called number. The Calling Agent
cannot select a restaurant by sending an arbitrary restaurant ID. A number
assigned to multiple restaurants is rejected as ambiguous.

## Routes

### `GET /api/internal/voice/restaurants`

Returns configured call destinations:

```json
[
  {
    "id": 1,
    "name": "Restaurant name",
    "phone_numbers": ["03000000000"],
    "currency": "PKR"
  }
]
```

### `GET /api/internal/voice/menu?called_number=03000000000`

Resolves the restaurant using the destination number and returns its menu,
including exact size keys, add-ons, descriptions, prices, currency, and
delivery fee. Each item and deal includes `available`. Unavailable dishes are
returned so the agent can say they are not currently for sale; categories
include only dishes that can be ordered. An empty available menu is returned
as a clear configuration error; the Calling Agent does not substitute sample
items.

### `POST /api/internal/voice/orders`

Accepts an explicitly confirmed order. The request includes the called number,
call idempotency key, fulfillment/address, expected total, and item lines with
platform item/deal IDs plus the expected name and description. The backend
rechecks availability, size, add-ons, description, and total against the live
database before saving an order with `source="phone"` and `status="pending"`.

Repeating the same idempotency key returns the original order. A stale menu or
price returns `409`, invalid selections return `422`, and failed service-key
authentication returns `401` or `503` if the key is not configured.

## Local startup

Run `setup-local.bat` once, then `run.bat`. The Calling Agent listens on port
8010 and the Restaurant AI Platform backend on port 8000. `GET /health` on the
Calling Agent reports whether this authenticated connection is ready.
