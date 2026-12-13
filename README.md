# Tinker Payments Python SDK

Python 3.9+ SDK with automatic authentication, payments, subscriptions and signed webhooks. Keep secret keys on the server.

## Install and configure

```bash
pip install tinker-payments
```

## Payments

```python
from tinker import TinkerClient
from tinker.exceptions import ApiError

client = TinkerClient("pk_test_xxx", "sk_test_xxx")

payment = client.transactions().initiate(
    {
        "amount": 1200,
        "currency": "KES",
        "gateway": "mpesa",
        "merchantReference": "ORDER-1001",
        "returnUrl": "https://merchant.example/payment/return",
        "customerPhone": "+254712345678",
    }
)

result = client.transactions().query(
    {
        "reference": "TP-REF-123",
        "gateway": "mpesa",
    }
)
```

Payments use currency units. Mpesa requires `customerPhone`; `returnUrl` is the browser destination, while webhooks are configured in the dashboard.

Any registered provider id works as `gateway`; `Gateways` lists `MPESA`, `PAYSTACK`, `STRIPE` and `PESAPAL`. List what each provider supports with `client.transactions().capabilities("KES", "KE")` (both filters optional). A status the SDK does not know is kept as sent; `completed` is reported as `success`.

### Apple Pay / Google Pay

Set `paymentMethod` to `apple_pay` or `google_pay` with the `stripe` gateway (`bnpl`: Klarna on Stripe Checkout); `customerEmail` is optional. Return `clientSecret` and `publishableKey` from `initiation_data` to the browser.

```python
payment = client.transactions().initiate(
    {
        "amount": 1200,
        "currency": "USD",
        "gateway": "stripe",
        "merchantReference": "ORDER-1002",
        "returnUrl": "https://merchant.example/payment/return",
        "paymentMethod": "apple_pay",
    }
)
secrets = {
    "clientSecret": payment.initiation_data["clientSecret"],
    "publishableKey": payment.initiation_data["publishableKey"],
}
```

```html
<div id="wallet"></div>
<p id="wallet-error" role="alert"></p>
<script src="https://js.stripe.com/v3/"></script>
<script type="module">
  const { clientSecret, publishableKey } = await fetch("/checkout/wallet", { method: "POST" }).then((r) => r.json());
  const stripe = Stripe(publishableKey);
  const elements = stripe.elements({ clientSecret });
  const wallet = elements.create("expressCheckout", { paymentMethods: { applePay: "always", googlePay: "always" } });
  wallet.mount("#wallet");
  wallet.on("confirm", async (event) => {
    const { error } = await stripe.confirmPayment({ elements, clientSecret, redirect: "if_required", confirmParams: { return_url: location.href } });
    if (error) {
      event.paymentFailed({ reason: "fail" });
      document.querySelector("#wallet-error").textContent = error.message;
    }
  });
</script>
```

The result arrives via `payment.*` webhooks. Apple Pay and Google Pay on the web need the checkout domain registered with Stripe.

### Configuration

Test key prefixes (`pk_test_` or `sk_test_`) select `https://sandbox-api.tinkerpayments.com/v1/`; other keys select `https://api.tinkerpayments.com/v1/`. Override with `TinkerClient(pk, sk, base_url="https://custom-host/v1")`; pass `session=` for a requests-compatible transport.

## Provider examples

Every provider takes the same request. Keys and values are fake.

```python
from tinker import FeatureNotSupportedError

tx = client.transactions()
return_url = "https://shop.example/return"

# Redirect (Paystack, Pesapal, PayPal, Flutterwave, DPO, Interswitch, Adyen, Plaid, hosted Stripe):
# send the customer to initiation_data["authorizationUrl"].
payment = tx.initiate(
    {
        "amount": 2500, "currency": "NGN", "gateway": "paystack",
        "merchantReference": "ORDER-1", "returnUrl": return_url,
        "customerEmail": "jane@example.com",
    }
)

# Phone approval (M-Pesa, MTN MoMo): no authorizationUrl. The customer approves on their phone
# and the result arrives as a payment.completed or payment.failed webhook.
tx.initiate(
    {
        "amount": 100, "currency": "KES", "gateway": "mpesa",
        "merchantReference": "ORDER-2", "returnUrl": return_url,
        "customerPhone": "+254712345678",
    }
)

# Klarna (paymentMethod "bnpl" on Stripe or Adyen) is captured at once. Adyen also needs country
# (AT DK FI DE NO SE CH NL GB US) and that country's currency.
tx.initiate(
    {
        "amount": 49.9, "currency": "EUR", "gateway": "adyen",
        "merchantReference": "ORDER-3", "returnUrl": return_url,
        "customerEmail": "jane@example.com", "country": "DE", "paymentMethod": "bnpl",
    }
)

# Plaid (plaid_transfer, plaid_payments): customerName is required.
# Payment Initiation INITIATED counts as paid.
tx.initiate(
    {
        "amount": 40, "currency": "GBP", "gateway": "plaid_payments",
        "merchantReference": "ORDER-4", "returnUrl": return_url,
        "customerEmail": "jane@example.com", "customerName": "Jane Doe", "country": "GB",
    }
)

# Ask first, then handle a refusal.
for p in tx.capabilities("KES", "KE")["providers"]:
    print(p["gateway"], p["capabilities"]["pay_mobile_money"])
try:
    tx.initiate(
        {
            "amount": 100, "currency": "KES", "gateway": "mpesa",
            "merchantReference": "ORDER-5", "returnUrl": return_url,
            "customerPhone": "+254712345678", "paymentMethod": "apple_pay",
        }
    )
except FeatureNotSupportedError as error:
    print(error.gateway, error.feature, error.alternatives)  # retry on one of alternatives
```

Pay-as-you-go apps use Tinker's provider credentials; your own need a paid plan (HTTP 403 `PAID_PLAN_REQUIRED`).

## Plan subscriptions

```python
subs = client.subscriptions()

subs.create_plan(
    {
        "name": "Pro",
        "amount": 1000,
        "currency": "KES",
        "intervals": ["monthly"],
        "description": "Pro plan",
        "is_active": True,
    }
)

subs.list_plans()
subs.create(
    {
        "plan_id": "plan_123",
        "gateway": "stripe",
        "customer": {
            "external_customer_id": "cust_123",
            "name": "Jane Doe",
            "email": "customer@example.com",
        },
    }
)
subs.list(plan_id="plan_123", external_customer_id="cust_123")
subs.list(limit=50, status="active")  # limit 1-500; without it all are returned
subs.update_plan("plan_123", {"name": "Pro", "amount": 1000, "currency": "KES", "intervals": ["monthly"]})
subs.delete_plan("plan_123")
subs.list_invoices(subscription_id="sub_123", page=1, page_size=25)  # all arguments optional
subs.cancel("sub_123")
subs.uncancel("sub_123")  # undo a cancellation scheduled for the period end; 409 SUBSCRIPTION_ENDED, SUBSCRIPTION_NOT_SCHEDULED_TO_CANCEL or UNCANCEL_NOT_SUPPORTED
```

`country` (ISO alpha-2) is optional on initiate and `subs.create`, `customerName` on initiate. `country` comes back on payments and `payment.*` webhooks.

## Managed recurring billing

Checkout uses exact integer minor-unit prices (`15000` = EUR 150.00), a `month` or `year` interval, and a quantity. The SDK does not convert prices or apply discounts. Responses are unwrapped data maps/objects.

| Method | Purpose |
|---|---|
| `checkout` | Create an exact-price recurring checkout |
| `expire_checkout` | Expire an abandoned checkout |
| `billing_resource` | Read a managed billing resource |
| `change_quantity` | Change the current quantity |
| `schedule_quantity` | Schedule a quantity change |
| `clear_scheduled_quantity` | Remove a scheduled quantity change |
| `set_cancel_at_renewal` | Set cancellation at renewal; pass false to clear it |
| `set_trial_end` | Move the next charge to a new trial end |
| `end_trial` | End a trial now and charge the full period |
| `billing_operation` | Recover the durable result by idempotency key |
| `payment_method_portal` | Create a short-lived hosted payment-method link |
| `billing_payment_history` | Read one page of captured payments and adjustments |

```python
from tinker import ManagedCheckout

billing = client.subscriptions()
billing.checkout(ManagedCheckout(
    external_customer_id="workspace-123", email="buyer@example.com", name="Buyer",
    currency="EUR", unit_amount=15000, quantity=3, interval="year",
    return_url="https://example.com/billing", idempotency_key="checkout-123",
))
billing.change_quantity("resource-id", 4, "quantity-123")
billing.set_cancel_at_renewal("resource-id", False, "resume-123")
billing.payment_method_portal("resource-id", "https://example.com/billing", "portal-123")
page = billing.billing_payment_history("resource-id", "", 0)
# After an uncertain command response, recover using the SAME key:
operation = billing.billing_operation("quantity-123")
```

Pass integers for minor-unit amounts, quantities and snapshots; do not convert through
floating-point prices. `ManagedCheckout` is an exported dataclass.

### Expiring an abandoned checkout

An abandoned checkout link can still be completed later and create a second subscription. `expire_checkout(id, key)` expires an open checkout so it can no longer be paid. It has three outcomes: an open checkout becomes expired (`status: "expired"`, `managed_state.status: "canceled"`); an already expired checkout is returned unchanged, so retrying is safe; a completed checkout returns HTTP 409 `CHECKOUT_COMPLETED` with `outcome: not_applied`, in which case read the checkout with `billing_resource` and use its subscription. A non-checkout ID returns HTTP 400 `INVALID_ID`. An expired checkout sends no `subscription.cancelled` webhook.

```python
billing.expire_checkout("checkout-id", "expire-checkout-1")
```

### Trials with a required payment method

Set `trial_days` (1 to 730) or an exact `trial_end` (timezone-aware `datetime`, 48 hours to 730 days ahead; cannot be combined with `trial_days`) to collect a card at checkout and charge first when the trial ends. The SDK sends `trial_days` only when it is above 0 and `trial_end` only when set, so checkouts without a trial keep working against servers released before trial support. A gateway without trial support returns HTTP 422 `FEATURE_NOT_SUPPORTED` with `outcome: not_applied`. Limiting a customer to one trial is the app's responsibility.

```python
billing.checkout(ManagedCheckout(
    external_customer_id="workspace-123", email="buyer@example.com", name="Buyer",
    currency="EUR", unit_amount=15000, quantity=3, interval="year",
    return_url="https://example.com/billing", idempotency_key="checkout-456",
    trial_days=14,
))
```

#### Changing the trial end

`set_trial_end(resource_id, end, key)` moves the next charge to `end` (1 hour to 730 days ahead). A trialing subscription can move earlier or later; a paid (`active`) subscription only to a time on or after `current_period_end`, and it then becomes `trialing` with nothing charged. Clear scheduled seat changes first. `end_trial(resource_id, key)` ends a trial now and charges the full period immediately; if the charge fails the subscription becomes `past_due`. State-dependent rejections return HTTP 502 `BILLING_GATEWAY_ERROR` with `outcome: not_applied`.

```python
from datetime import datetime, timedelta, timezone

billing.set_trial_end("resource-id", datetime.now(timezone.utc) + timedelta(days=30), "trial-end-1")
billing.end_trial("resource-id", "end-trial-1")
```

Ending a trial early sends `invoice.paid` and `payment.updated` (not `subscription.renewed`). Extending a paid subscription produces a €0 `invoice.paid`.

Checkout and billing resource responses include a provider-neutral `managed_state` map: `status` (`pending`, `trialing`, `active`, `past_due`, `paused` or `canceled`), `trial_ends_at`, `current_period_end` and `cancel_at_period_end`. Read it instead of raw provider fields; grant access while `status` is `trialing` or `active` and `current_period_end` is in the future. Managed subscription webhooks carry `billing_status` and `trial_ends_at`, and `subscription.trial_will_end` arrives up to three days before the trial ends. The trial's €0 invoice sends `invoice.paid` with amount 0 and is not a payment.

Use a stable key per mutation and reuse it with the same payload after a lost response. Recover through the operation lookup; missing or pending results remain uncertain. Only an explicit `outcome` of `not_applied` confirms no mutation.

The payment-method portal changes payment details only; quantity, price and overdue invoice payment are separate actions. It requires an app-owned managed subscription with a dedicated customer. Reuse the operation key after a lost response and use a new key for a deliberately new session after expiry.

For payment history, keep the returned `snapshot` across `next_cursor` pages until `has_more` is false. Amounts are integer minor units and timestamps are UTC RFC3339. History covers captured cash, tax-exclusive eligible amounts, refunds, and dispute principal withdrawals/reinstatements (`reverses_id` identifies the reversed withdrawal).

Quarantine items with `reconciliation_reason` and verify every page before committing a scan. The snapshot is an event cutoff, not an immutable provider snapshot: rescan from the first page to discover later adjustments, then apply facts idempotently by payment/adjustment ID. Zero-cash invoices advance pagination without an item. Processing/dispute fees are excluded from eligible principal; currency conversion and customer credits need explicit reconciliation.

## Customer access

Server-side access for one-time products and subscriptions, keyed by your own customer ID. An unknown customer fails with 404 `CUSTOMER_NOT_FOUND`. Responses are unwrapped data (dicts; lists are lists).

```python
customers = client.customers()
page = customers.list_customers("cust", 1, 50)  # search is a prefix of the customer ID or email; all arguments optional, at most 50 per page; returns items, total, page, page_size
customer = customers.get_customer("cust_123")
pro = customers.get_entitlement("cust_123", "pro")
if pro["is_active"]:
    ...  # grant access

customers.grant_promotional_entitlement("cust_123", "pro", duration="P1W")  # or end_time=RFC3339, not both; neither sends lifetime: true, access until revoked
customers.revoke_promotional_entitlements("cust_123", "pro")
customers.alias("cust_123", "anon_456")
customers.transfer("anon_456", "cust_123")
customers.set_attributes("cust_123", {"$email": "jane@example.com"})  # None removes an attribute
offerings = customers.get_offerings("cust_123")  # current_offering_identifier, experiment, offerings
token = customers.create_token("cust_123", expires_in=3600)  # token, public_key, expires_at; 60 to 86400 seconds, default 3600; the app needs a public key first: new apps get one automatically, otherwise 409 PUBLIC_KEY_REQUIRED
```

Catalogue and reporting:

```python
pro = client.entitlements().create({"identifier": "pro", "display_name": "Pro"})
client.entitlements().attach_products(pro["id"], [product_id])  # also detach_products, list, get, update, delete
client.products().create({"name": "Credit pack", "price": 5, "currency": "USD", "access_period": "P30D"})  # list, get, update
client.products().list(limit=50, type="one_time")  # or "subscription"; limit 1-500
client.offerings().create({"identifier": "default", "is_current": True, "packages": [{"identifier": "monthly", "product_id": product_id}]})  # list, get, update, delete
client.experiments().create({"name": "Price test", "control_offering_id": a, "treatment_offering_id": b})  # list, get, stop; an experiment's offering IDs are None once the offering is deleted, and results include revenue_by_currency per variant
client.integrations().put("slack", {"secret": webhook_url, "enabled": True})  # list, delete, test (kind: slack, segment, mixpanel)
client.metrics().get("2026-01-01", "2026-01-31")  # both dates optional
client.subscriptions().list_invoices("sub_123", 1, 25)  # all arguments optional; returns items, total, page, page_size
client.subscriptions().list_renewal_prompts("sub_123", 1, 25)  # same paging and result shape
client.subscriptions().send_renewal_prompt("sub_123")
```

Initiate payloads accept `productId`, `externalCustomerId` and `presentedOfferingId`. Webhooks add `subscription.billing_issue`, `subscription.uncancelled`, `subscription.product_changed`, `subscription.extended`, `customer.transferred`, `purchase.completed`, `entitlement.granted`, `entitlement.revoked` and `entitlement.expired`.

## Refunds, wallet withdrawals and checkout cancellation

The app owner must enable withdrawal requests in app settings. A payout is a withdrawal from the merchant's wallet to its own active, verified payout method. Amounts use currency units: withdrawing JPY 100 with a fee of 2 reserves 100 and pays 98. Obtain a quote and pass its `fee_amount` as `expected_fee_amount`; a fee conflict includes a refreshed quote in the structured API error. No method accepts arbitrary recipient banking details.

Supply a stable `Idempotency-Key` for every refund, payout or cancellation request. Keys are trimmed and must be 1–255 UTF-8 bytes. Reuse the same key and semantic request after transport failures; a changed request conflicts. A replay returns the original resource and fee snapshot. Start a new key for a new intended operation.

A refund's `pending_review`/`approved` state and a payout's `pending_approval`/`approved` state are not completion. Only `refunded`, `paid` or provider-confirmed `cancelled` establishes completion. Preserve cancellation `outcome_unknown` and poll by ID; do not blindly submit another request. An unsupported feature raises HTTP 422 `FEATURE_NOT_SUPPORTED` as `FeatureNotSupportedError` (an `ApiError`) with `gateway`, `feature` and `alternatives`. Lifecycle conflicts use HTTP 409; replaying a persisted rejection retains its 422/409 result.

Refund history includes refundable amounts and `refund_capability` (`amount_decimals` is the currency's decimal places). Cancellation history includes `capability`, the newest 100 requests and `has_more`; retrieve older known requests by ID. Payout listing accepts `page`, `per_page` (maximum 100), `status` and `currency`. Reads are scoped to the app; payout reads show only requests attributed to that app.

```python
tx = client.transactions()
review = tx.refund(payment_id, {"reason": "requested_by_customer", "amount": 100}, "refund-order-42")
print(review["refund"]["status"])
payouts = client.payouts()
destinations = payouts.methods()
destination = next(method for method in destinations if method["status"] == "active" and method["is_verified"])
quote = payouts.quote({"payout_method_id": destination["id"], "amount": 100, "currency": destination["currency"]})
requested = payouts.request_payout({"payout_method_id": destination["id"], "amount": 100, "currency": destination["currency"], "expected_fee_amount": quote["fee_amount"]}, "withdrawal-42")
print(payouts.get(requested["withdrawal"]["id"])["status"])
try:
    result = tx.cancel_checkout(unpaid_payment_id, {"reason": "Customer left checkout"}, "cancel-order-42")
    print(tx.get_cancellation(unpaid_payment_id, result["cancellation"]["id"])["status"])
except ApiError as error:  # from tinker.exceptions import ApiError
    print(error.error_code, error.error_details)
```

`transactions()` also exposes `refunds`, `get_refund` and `cancellations`; `payouts().list()` accepts typed pagination filters. The public `tinker.lifecycle` module provides TypedDict request/result/resource schemas and Literal status/reason types. Client stubs expose the new manager; `ApiError.error_details` is the API `error.details`; `details`, the complete envelope, is deprecated.

Cancellation resources expose `payment_conflict` when later successful payment evidence conflicts with expiry. Treat successful payment as authoritative and use the refund workflow where appropriate.

## Webhooks

```python
event = client.webhooks().handle(raw_body)
if not client.webhooks().verify_signature(event, webhook_secret):
    raise ValueError("Invalid webhook signature")
transaction = event.to_transaction()  # None for setup/lifecycle events
```

Verify the signature before consuming fields or converting the event to a transaction; reuse the parsed event rather than reading the request body twice. Deduplicate by event ID. The SDK verifies HMAC-SHA256 over the envelope excluding `security`, using the server's field order, map ordering and escaping.

After verification, acknowledge `setup.webhook_test` (`source: onboarding`) with HTTP 200, 202 or 204; it needs no payment lookup or fulfillment. The signed lifecycle events `refund.updated.v1`, `withdrawal.updated.v1` and `checkout.cancellation.updated.v1` carry `data.resource` with `source: payment`. Their typed resources never convert into payment transactions. Poll request IDs if delivery is delayed. A dispute amount is `amount_minor / 10^amount_exponent`; do not assume two decimals.

## Errors and response metadata

API errors retain `http_status`, `error_code`, `provider_code`, `request_id`, `retry_after`, `outcome` and the API `error.details` in `error_details` (`details`, the whole body, is deprecated). Request IDs prefer the response body over `X-Request-ID`; `Retry-After` remains its original string. Non-JSON HTTP failures retain status/headers and an uncertain outcome. Only an explicit `not_applied` outcome confirms no mutation. Managers unwrap response `data`; use `get_last_meta()` for request metadata and `client.get_last_auth_meta()` for authentication metadata. While an `initiate` with the same key is still processing, the transaction carries `operation_id` and `execution_status`; retry with the same key. A non-JSON success response or an invalid key raises `InvalidPayloadError`.

```python
try:
    client.transactions().query({"reference": "TP-REF-123", "gateway": "mpesa"})
except ApiError as error:
    print(error.error_code, error.error_details)
```

## Development

```sh
python -m pip install -e '.[dev]'
ruff check .
python -m unittest discover -s tests -v
```
