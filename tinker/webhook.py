"""Webhook parsing and signature verification helpers."""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, cast

from .exceptions import InvalidPayloadError
from .lifecycle import Cancellation, Payout, Refund
from .models import Transaction


def _encode_float(value: float) -> str:
    if value == 0:
        return "0"
    text = repr(value)
    if 1e-6 <= abs(value) < 1e21:
        text = format(Decimal(text), "f")
        return text.rstrip("0").rstrip(".") if "." in text else text
    mantissa, _, exponent = text.partition("e")
    return f"{mantissa.removesuffix('.0')}e{exponent[0]}{int(exponent[1:])}"


def _encode(value: Any) -> str:
    if isinstance(value, float):
        return _encode_float(value)
    if isinstance(value, dict):
        items = (
            f"{json.dumps(key, ensure_ascii=False)}:{_encode(item)}"
            for key, item in value.items()
        )
        return "{" + ",".join(items) + "}"
    if isinstance(value, list):
        return "[" + ",".join(_encode(item) for item in value) + "]"
    return json.dumps(value, ensure_ascii=False)


@dataclass(frozen=True)
class WebhookSecurity:
    signature: str = ""
    algorithm: str = "HMAC-SHA256"


@dataclass(frozen=True)
class WebhookMeta:
    version: str = "1.0"
    app_id: str = ""
    gateway: str | None = None


@dataclass(frozen=True)
class OnboardingEventData:
    message: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> OnboardingEventData:
        return cls(message=str(data.get("message", "")))


def lifecycle_resource(data: dict[str, Any]) -> dict[str, Any]:
    resource = data.get("resource")
    if not isinstance(resource, dict):
        raise InvalidPayloadError("Missing resource in lifecycle webhook")
    return resource


def _opt(data: dict[str, Any], key: str) -> str | None:
    return str(data[key]) if data.get(key) is not None else None


def _int(data: dict[str, Any], key: str) -> int | None:
    value = data.get(key)
    return int(value) if isinstance(value, (int, float)) else None


def _ids(data: dict[str, Any], key: str = "entitlement_ids") -> list[str]:
    value = data.get(key)
    return [str(item) for item in value] if isinstance(value, list) else []


@dataclass(frozen=True)
class EntitlementEventData:
    external_customer_id: str
    entitlement_ids: list[str]
    store: str
    period_type: str
    expiration_at: str | None
    id: str | None = None
    transaction_id: str | None = None
    product_id: str | None = None
    amount: float | None = None
    currency: str | None = None
    purchased_at: str | None = None
    presented_offering_id: str | None = None
    revoked_at: str | None = None
    environment: str | None = None
    original_transaction_id: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EntitlementEventData:
        return cls(
            external_customer_id=str(data.get("external_customer_id", "")),
            entitlement_ids=_ids(data),
            store=str(data.get("store", "")),
            period_type=str(data.get("period_type", "")),
            expiration_at=_opt(data, "expiration_at"),
            id=_opt(data, "id"),
            transaction_id=_opt(data, "transaction_id"),
            product_id=_opt(data, "product_id"),
            amount=float(data["amount"]) if data.get("amount") is not None else None,
            currency=_opt(data, "currency"),
            purchased_at=_opt(data, "purchased_at"),
            presented_offering_id=_opt(data, "presented_offering_id"),
            revoked_at=_opt(data, "revoked_at"),
            environment=_opt(data, "environment"),
            original_transaction_id=_opt(data, "original_transaction_id"),
        )


@dataclass(frozen=True)
class CustomerEventData:
    transferred_from: list[str]
    transferred_to: list[str]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CustomerEventData:
        return cls(_ids(data, "transferred_from"), _ids(data, "transferred_to"))


@dataclass(frozen=True)
class RefundEventData:
    resource: Refund

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RefundEventData:
        return cls(cast(Refund, lifecycle_resource(data)))


@dataclass(frozen=True)
class WithdrawalEventData:
    resource: Payout

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WithdrawalEventData:
        return cls(cast(Payout, lifecycle_resource(data)))


@dataclass(frozen=True)
class CheckoutCancellationEventData:
    resource: Cancellation

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CheckoutCancellationEventData:
        return cls(cast(Cancellation, lifecycle_resource(data)))


@dataclass(frozen=True)
class PaymentEventData:
    id: str
    status: str
    reference: str
    amount: float
    currency: str
    channel: str
    created_at: str
    paid_at: str | None
    country: str | None = None
    refunded_amount: float | None = None
    refund: dict[str, Any] | None = None
    subscription_id: str | None = None
    external_customer_id: str | None = None
    observation_id: str | None = None
    attempt_id: str | None = None
    operation_id: str | None = None
    refunded_minor: int | None = None
    chargeback: bool | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PaymentEventData:
        refund = data.get("refund")
        return cls(
            id=str(data.get("id") or data.get("payment_id") or ""),
            status=str(data.get("status", "pending")),
            reference=str(data.get("reference", "")),
            amount=float(data.get("amount", 0)),
            currency=str(data.get("currency", "")),
            channel=str(data.get("channel", "")),
            created_at=str(data.get("created_at", "")),
            paid_at=str(data["paid_at"]) if data.get("paid_at") is not None else None,
            country=str(data["country"]) if data.get("country") else None,
            refunded_amount=float(data["refunded_amount"])
            if isinstance(data.get("refunded_amount"), (int, float))
            else None,
            refund=refund if isinstance(refund, dict) else None,
            subscription_id=_opt(data, "subscription_id"),
            external_customer_id=_opt(data, "external_customer_id"),
            observation_id=_opt(data, "observation_id"),
            attempt_id=_opt(data, "attempt_id"),
            operation_id=_opt(data, "operation_id"),
            refunded_minor=_int(data, "refunded_minor"),
            chargeback=data.get("chargeback"),
        )


@dataclass(frozen=True)
class DisputeEventData:
    dispute_case_id: str
    normalized_case_status: str
    occurred_at: str | None = None
    deadline_at: str | None = None
    amount_minor: int | None = None
    currency: str | None = None
    submission_id: str | None = None
    submission_type: str | None = None
    submission_status: str | None = None
    amount_exponent: int | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DisputeEventData:
        return cls(
            dispute_case_id=str(data.get("dispute_case_id", "")),
            normalized_case_status=str(data.get("normalized_case_status", "")),
            occurred_at=_opt(data, "occurred_at"),
            deadline_at=_opt(data, "deadline_at"),
            amount_minor=_int(data, "amount_minor"),
            amount_exponent=_int(data, "amount_exponent"),
            currency=_opt(data, "currency"),
            submission_id=_opt(data, "submission_id"),
            submission_type=_opt(data, "submission_type"),
            submission_status=_opt(data, "submission_status"),
        )


@dataclass(frozen=True)
class SubscriptionEventData:
    id: str
    status: str
    plan_id: str
    account_id: str
    current_period_start: str | None
    current_period_end: str | None
    created_at: str
    cancelled_at: str | None
    paused_at: str | None
    reactivated_at: str | None
    billing_status: str | None = None
    trial_ends_at: str | None = None
    product_id: str | None = None
    entitlement_ids: list[str] | None = None
    store: str | None = None
    period_type: str | None = None
    expiration_at: str | None = None
    grace_period_expiration_at: str | None = None
    external_customer_id: str | None = None
    cancel_reason: str | None = None
    expiration_reason: str | None = None
    environment: str | None = None
    presented_offering_id: str | None = None
    transaction_id: str | None = None
    original_transaction_id: str | None = None
    previous_product_id: str | None = None
    previous_expiration_at: str | None = None
    quantity: int | None = None
    unit_amount_minor: int | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SubscriptionEventData:
        current_start = data.get("current_period_start")
        return cls(
            id=str(data.get("subscription_id", data.get("id", ""))),
            status=str(data.get("status", "")),
            plan_id=str(data.get("plan_id", "")),
            account_id=str(data.get("account_id", data.get("customer_id", ""))),
            current_period_start=str(current_start)
            if current_start is not None
            else None,
            current_period_end=(
                str(data["current_period_end"])
                if data.get("current_period_end") is not None
                else None
            ),
            created_at=str(data.get("created_at") or current_start or ""),
            cancelled_at=str(data["cancelled_at"])
            if data.get("cancelled_at") is not None
            else None,
            paused_at=str(data["paused_at"])
            if data.get("paused_at") is not None
            else None,
            reactivated_at=str(data["reactivated_at"])
            if data.get("reactivated_at") is not None
            else None,
            billing_status=str(data["billing_status"])
            if data.get("billing_status") is not None
            else None,
            trial_ends_at=str(data["trial_ends_at"])
            if data.get("trial_ends_at") is not None
            else None,
            product_id=_opt(data, "product_id"),
            entitlement_ids=_ids(data),
            store=_opt(data, "store"),
            period_type=_opt(data, "period_type"),
            expiration_at=_opt(data, "expiration_at"),
            grace_period_expiration_at=_opt(data, "grace_period_expiration_at"),
            external_customer_id=_opt(data, "external_customer_id"),
            cancel_reason=_opt(data, "cancel_reason"),
            expiration_reason=_opt(data, "expiration_reason"),
            environment=_opt(data, "environment"),
            presented_offering_id=_opt(data, "presented_offering_id"),
            transaction_id=_opt(data, "transaction_id"),
            original_transaction_id=_opt(data, "original_transaction_id"),
            previous_product_id=_opt(data, "previous_product_id"),
            previous_expiration_at=_opt(data, "previous_expiration_at"),
            quantity=_int(data, "quantity"),
            unit_amount_minor=_int(data, "unit_amount_minor"),
        )


@dataclass(frozen=True)
class InvoiceEventData:
    id: str
    status: str
    invoice_number: str
    amount: float
    currency: str
    subscription_id: str
    created_at: str
    paid_at: str | None
    external_customer_id: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> InvoiceEventData:
        return cls(
            id=str(data.get("invoice_id", data.get("id", ""))),
            status=str(data.get("status", "")),
            invoice_number=str(data.get("invoice_number", "")),
            amount=float(data.get("amount", 0)),
            currency=str(data.get("currency", "")),
            subscription_id=str(data.get("subscription_id", "")),
            created_at=str(data.get("created_at", "")),
            paid_at=str(data["paid_at"]) if data.get("paid_at") is not None else None,
            external_customer_id=_opt(data, "external_customer_id"),
        )


@dataclass(frozen=True)
class SettlementEventData:
    id: str
    status: str
    amount: float
    net_amount: float | None
    currency: str
    settlement_date: str
    created_at: str
    processed_at: str | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SettlementEventData:
        return cls(
            id=str(data.get("settlement_id", data.get("id", ""))),
            status=str(data.get("status", "")),
            amount=float(data.get("amount", 0)),
            net_amount=float(data["net_amount"])
            if data.get("net_amount") is not None
            else None,
            currency=str(data.get("currency", "")),
            settlement_date=str(data.get("settlement_date", "")),
            created_at=str(data.get("created_at", "")),
            processed_at=str(data["processed_at"])
            if data.get("processed_at") is not None
            else None,
        )


@dataclass(frozen=True)
class WebhookEvent:
    id: str
    type: str
    source: str
    timestamp: str
    data: (
        RefundEventData
        | WithdrawalEventData
        | CheckoutCancellationEventData
        | PaymentEventData
        | SubscriptionEventData
        | InvoiceEventData
        | SettlementEventData
        | OnboardingEventData
        | EntitlementEventData
        | CustomerEventData
        | DisputeEventData
    )
    meta: WebhookMeta
    security: WebhookSecurity
    raw_data: dict[str, Any]
    raw_meta: dict[str, Any]

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> WebhookEvent:
        source = str(payload.get("source", ""))
        data_input = payload.get("data")
        meta_input = payload.get("meta")
        raw_data = data_input if isinstance(data_input, dict) else {}
        raw_meta = meta_input if isinstance(meta_input, dict) else {}
        event_data: (
            RefundEventData
            | WithdrawalEventData
            | CheckoutCancellationEventData
            | PaymentEventData
            | SubscriptionEventData
            | InvoiceEventData
            | SettlementEventData
            | OnboardingEventData
            | EntitlementEventData
            | CustomerEventData
            | DisputeEventData
        )

        if source == "entitlement" or (
            source == "payment" and payload.get("type") == "purchase.completed"
        ):
            event_data = EntitlementEventData.from_dict(raw_data)
        elif source == "customer":
            event_data = CustomerEventData.from_dict(raw_data)
        elif source == "dispute":
            event_data = DisputeEventData.from_dict(raw_data)
        elif source == "payment" and str(payload.get("type", "")).startswith(
            "checkout.cancellation.updated."
        ):
            event_data = CheckoutCancellationEventData.from_dict(raw_data)
        elif source == "payment" and str(payload.get("type", "")).startswith(
            "refund.updated."
        ):
            event_data = RefundEventData.from_dict(raw_data)
        elif source == "payment" and str(payload.get("type", "")).startswith(
            "withdrawal.updated."
        ):
            event_data = WithdrawalEventData.from_dict(raw_data)
        elif source == "onboarding":
            event_data = OnboardingEventData.from_dict(raw_data)
        elif source == "payment":
            event_data = PaymentEventData.from_dict(raw_data)
        elif source == "subscription":
            event_data = SubscriptionEventData.from_dict(raw_data)
        elif source == "invoice":
            event_data = InvoiceEventData.from_dict(raw_data)
        elif source == "settlement":
            event_data = SettlementEventData.from_dict(raw_data)
        else:
            raise InvalidPayloadError(f"Unknown webhook source: {source}")

        security_value = payload.get("security")
        security_input = security_value if isinstance(security_value, dict) else {}

        return cls(
            id=str(payload.get("id", "")),
            type=str(payload.get("type", "")),
            source=source,
            timestamp=str(payload.get("timestamp", "")),
            data=event_data,
            meta=WebhookMeta(
                version=str(raw_meta.get("version", "1.0")),
                app_id=str(raw_meta.get("app_id", "")),
                gateway=str(raw_meta["gateway"])
                if raw_meta.get("gateway") is not None
                else None,
            ),
            security=WebhookSecurity(
                signature=str(security_input.get("signature", "")),
                algorithm=str(security_input.get("algorithm", "HMAC-SHA256")),
            ),
            raw_data=raw_data,
            raw_meta=raw_meta,
        )

    def is_checkout_cancellation(self) -> bool:
        return self.source == "payment" and self.type.startswith(
            "checkout.cancellation.updated."
        )

    def is_dispute_event(self) -> bool:
        return self.source == "dispute"

    def is_onboarding_event(self) -> bool:
        return self.source == "onboarding"

    def is_setup_test(self) -> bool:
        """Identify a setup test; verify its signature before acknowledging."""
        return self.is_onboarding_event() and self.type == "setup.webhook_test"

    def to_transaction(self) -> Transaction | None:
        if self.source != "payment" or not isinstance(self.data, PaymentEventData):
            return None

        return Transaction.from_dict(
            {
                "id": self.data.id,
                "status": self.data.status,
                "reference": self.data.reference,
                "amount": self.data.amount,
                "currency": self.data.currency,
                "channel": self.data.channel,
                "created_at": self.data.created_at,
                "paid_at": self.data.paid_at,
                **({"country": self.data.country} if self.data.country else {}),
            }
        )


class WebhookHandler:
    def handle(self, payload: str | dict[str, Any]) -> WebhookEvent:
        if isinstance(payload, str):
            try:
                data = json.loads(payload)
            except json.JSONDecodeError as exc:
                raise InvalidPayloadError(f"Invalid JSON payload: {exc}") from exc
        else:
            data = payload

        if not isinstance(data, dict):
            raise InvalidPayloadError("Webhook payload must be an object")

        return WebhookEvent.from_dict(data)

    def handle_as_transaction(
        self, payload: str | dict[str, Any]
    ) -> Transaction | None:
        event = self.handle(payload)
        return event.to_transaction()

    def verify_signature(
        self,
        payload: WebhookEvent | str | dict[str, Any],
        webhook_secret: str,
    ) -> bool:
        if not webhook_secret:
            return False

        event = payload if isinstance(payload, WebhookEvent) else self.handle(payload)
        signature = event.security.signature
        if event.security.algorithm != "HMAC-SHA256" or not signature.startswith(
            "sha256="
        ):
            return False

        payload_without_security = {
            "id": event.id,
            "type": event.type,
            "source": event.source,
            "timestamp": event.timestamp,
            "data": self._sort_maps(event.raw_data),
            "meta": self._sort_maps(event.raw_meta),
        }

        encoded = _encode(payload_without_security)
        for char in ("<", ">", "&", "\u2028", "\u2029"):
            encoded = encoded.replace(char, f"\\u{ord(char):04x}")
        computed = (
            "sha256="
            + hmac.new(
                webhook_secret.encode("utf-8"),
                encoded.encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
        )

        return hmac.compare_digest(signature, computed)

    def _sort_maps(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {key: self._sort_maps(value[key]) for key in sorted(value)}
        if isinstance(value, list):
            return [self._sort_maps(item) for item in value]
        return value
