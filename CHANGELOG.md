# Changelog

## 0.8.0

- `RefundCapability.amount_decimals`; dispute `amount_exponent`; more `PaymentDetail` fields; payment, subscription and invoice webhook data add the remaining contract fields.
- Token request failures raise `ApiError` with `http_status`, `error_code`, `retry_after` and `details`.
- **Breaking:** `ApiError.details` is the API `error.details`, not the whole body; the constructor argument is now `body`.
- **Breaking:** an invalid `Idempotency-Key` raises `InvalidPayloadError`, not `ValueError`.
- `Transaction.operation_id` and `execution_status` for an initiation still processing.
- Initiate sends `product_id`, `external_customer_id` and `presented_offering_id`.
- A non-JSON success response raises `InvalidPayloadError`.
