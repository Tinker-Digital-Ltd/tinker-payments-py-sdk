# Changelog

## 0.8.0

- `RefundCapability.amount_decimals`; dispute `amount_exponent`; more `PaymentDetail` fields; payment, subscription and invoice webhook data add the remaining contract fields.
- Token request failures raise `ApiError` with `http_status`, `error_code`, `retry_after` and `details`.
