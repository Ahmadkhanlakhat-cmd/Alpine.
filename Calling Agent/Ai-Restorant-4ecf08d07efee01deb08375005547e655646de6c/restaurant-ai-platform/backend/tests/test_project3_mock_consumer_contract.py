"""Consumer scenarios for the proposed contract; the adapter below is a test double."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import httpx
import pytest


def load_fixture(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Fixture unavailable: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PROJECT = Path(__file__).resolve().parents[2]
cart = load_fixture("local_cart_parser", PROJECT / "backend" / "app" / "cart.py")
contract = load_fixture(
    "shared_mock_whatsapp_contract",
    PROJECT.parent / "Restaurant-Management-System" / "backend" / "tests" / "mock_whatsapp_contract.py",
)


class MockConversation:
    """Single authenticated fixture conversation. The inbox and operations are in-memory."""

    def __init__(self, client):
        self.client = client
        self.inbox = {}
        self.quote = None
        self.lines = None
        self.pending = {}
        self.confirmations = {}

    def event(self, envelope):
        account = envelope["account_id"]
        message_id = envelope.get("provider_message_id")
        if not message_id:
            raise ValueError("missing provider message ID")
        if (account, envelope["sender_id"]) != (contract.ACCOUNT, contract.SENDER):
            raise ValueError("wrong conversation")
        key = (account, message_id)
        if key in self.inbox:
            previous, result = self.inbox[key]
            if previous != envelope:
                raise ValueError("provider message payload changed")
            return result
        kind = envelope["kind"]
        if kind == "menu":
            response = self.client.get("catalog")
            response.raise_for_status()
            result = response.json()
        elif kind == "order":
            # Supplied natural-language normalization stands in for the AI provider.
            parsed = cart.parse_order_request(
                envelope["normalized_order"],
                [{"id": contract.ITEM, "name": "Margherita Pizza", "sizes": {"Large": 1}, "price": 1}],
                [],
            )
            self.lines = [{"item_id": line["item_id"], "quantity": line["quantity"],
                           "options": [contract.OPTION] if line["size"] == "Large" else []}
                          for line in parsed["lines"]]
            response = self.client.post("quotes", json=contract.quote_request(self.lines))
            response.raise_for_status()
            self.quote = result = response.json()
        else:
            quote_id = envelope["quote_id"]
            if self.quote is None or self.quote["quote_id"] != quote_id:
                raise ValueError("confirmation must match the current quote")
            if quote_id not in self.confirmations:
                operation = str(uuid5(NAMESPACE_URL, f"{contract.RESTAURANT}/{account}/{quote_id}/{message_id}"))
                self.confirmations[quote_id] = operation
                self.pending[operation] = contract.confirmation(self.quote, message_id)
            operation = self.confirmations[quote_id]
            payload = self.pending[operation]
            if payload["provider_message_id"] != message_id:
                raise ValueError("confirmation is already in progress")
            result = self.submit(operation, payload)
        self.inbox[key] = deepcopy(envelope), result
        return result

    def submit(self, operation, payload):
        for attempt in range(2):
            try:
                response = self.client.post("orders", json=payload, headers={"Idempotency-Key": operation})
                response.raise_for_status()
                return response.json()
            except httpx.TimeoutException:
                response = self.client.get(f"order-operations/{operation}",
                                           headers={"X-Channel-Sender": contract.SENDER})
                if response.status_code == 200:
                    return response.json()
                if response.status_code != 404 or attempt == 1:
                    response.raise_for_status()
        raise AssertionError("No retry outcome")


def event(kind, number, **fields):
    return {"kind": kind, "account_id": contract.ACCOUNT, "sender_id": contract.SENDER,
            "provider_message_id": f"fixture-message-{number}", **fields}


def order(language_text, normalized, number=2):
    return event("order", number, text=language_text, normalized_order=normalized)


@pytest.mark.parametrize(("message", "normalized"), [
    ("2 large Margherita Pizza please", "2 large Margherita Pizza please"),
    ("do large Margherita Pizza chahiye", "do large Margherita Pizza chahiye"),
    ("دو بڑے مارگریٹا پیزا", "2 large Margherita Pizza"),
])
def test_whatsapp_menu_multilingual_quote_and_duplicate_confirmation(message, normalized):
    mock = contract.Contract()
    with mock.client() as client:
        chat = MockConversation(client)
        menu = chat.event(event("menu", 1))
        assert menu["items"][0]["id"] == contract.ITEM
        quote = chat.event(order(message, normalized))
        assert quote["total_minor"] == 2400
        confirm = event("confirm", 3, quote_id=quote["quote_id"])
        accepted = chat.event(confirm)
        assert chat.event(confirm) == accepted
        stored_payload, _ = next(iter(mock.operations.values()))
        assert json.loads(stored_payload)["provider_message_id"] == confirm["provider_message_id"]
        assert len(mock.orders) == 1 and mock.pos == mock.kitchen == [accepted["order_id"]]
        with pytest.raises(ValueError, match="already in progress"):
            chat.event(event("confirm", 4, quote_id=quote["quote_id"]))


@pytest.mark.parametrize("committed_before_timeout", [False, True])
def test_timeout_recovers_or_replays_with_same_operation(committed_before_timeout):
    mock = contract.Contract()
    attempts = []
    lookups = []

    def handler(request):
        if request.method == "POST" and request.url.path.endswith("/orders"):
            attempts.append((request.headers["Idempotency-Key"], request.content))
            if len(attempts) == 1:
                if committed_before_timeout:
                    assert mock.handle(request).status_code == 201
                    mock.clock = 999
                raise httpx.ReadTimeout("fixture timeout", request=request)
        result = mock.handle(request)
        if "/order-operations/" in request.url.path:
            lookups.append(result.status_code)
        return result

    with mock.client(handler=handler) as client:
        chat = MockConversation(client)
        quote = chat.event(order("2 large Margherita Pizza", "2 large Margherita Pizza"))
        accepted = chat.event(event("confirm", 3, quote_id=quote["quote_id"]))
    assert accepted["order_id"] == mock.pos[0] == mock.kitchen[0]
    assert len(mock.orders) == 1
    assert lookups == ([200] if committed_before_timeout else [404])
    if not committed_before_timeout:
        assert len(attempts) == 2 and attempts[0] == attempts[1]
    else:
        assert len(attempts) == 1


def test_missing_provider_id_and_changed_cart_do_not_submit():
    mock = contract.Contract()
    with mock.client() as client:
        chat = MockConversation(client)
        malformed = event("menu", 1)
        del malformed["provider_message_id"]
        with pytest.raises(ValueError, match="missing provider"):
            chat.event(malformed)
        first = chat.event(order("2 large Margherita Pizza", "2 large Margherita Pizza"))
        second = chat.event(order("3 large Margherita Pizza", "3 large Margherita Pizza", number=4))
        assert second["total_minor"] == 3600
        with pytest.raises(ValueError, match="current quote"):
            chat.event(event("confirm", 3, quote_id=first["quote_id"]))
        assert not mock.orders


def test_chat_input_retains_provider_id_and_accepts_existing_dashboard_payloads():
    schemas = load_fixture("local_chat_schema", PROJECT / "backend" / "app" / "schemas.py")
    payload = {"restaurant_id": 7, "message": "fixture", "customer_key": "fixture-sender"}
    assert schemas.ChatRequest.model_validate(payload).provider_message_id is None
    received = schemas.ChatRequest.model_validate(payload | {"provider_message_id": "fixture-provider-message"})
    assert received.provider_message_id == "fixture-provider-message"
