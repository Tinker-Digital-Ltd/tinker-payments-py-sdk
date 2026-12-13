# Changelog

## Unreleased

- Requires the next backend release.
- `RefundCapability.amount_decimals`; dispute `amount_exponent`; more `PaymentDetail` fields; payment, subscription and invoice webhook data add the remaining contract fields.
- `ApiError.error_details` is the API `error.details`; `details` (the whole body) is deprecated.
- Token request failures raise `ApiError` with `http_status`, `error_code`, `retry_after` and `details`.
- `Transaction.operation_id` and `execution_status` for an initiation still processing.
- Initiate sends `product_id`, `external_customer_id` and `presented_offering_id`.
- A non-JSON success response raises `InvalidPayloadError`; an invalid `Idempotency-Key` does too (still a `ValueError`).
