---
title: Checkout API Reference
owner: api-team
service: checkout-api
timestamp: 2026-06-10T12:00:00Z
acl: backend,platform,sre
---

# Checkout API Reference

## Overview

The `checkout-api` service exposes the endpoints used by the storefront to
create, confirm, and cancel checkout sessions. It is owned by the
api-team and depends on the payment-gateway service for authorization.

## POST /checkout/session

Creates a new checkout session. Accepts a cart ID and returns a session
token valid for 15 minutes. If the cart is empty, the endpoint returns
`400 invalid_cart`.

## POST /checkout/confirm

Confirms a checkout session and calls the payment gateway to authorize
the charge.

### Payment Gateway Timeout Behavior

If the payment gateway does not respond within 3000ms, `/checkout/confirm`
returns `504 payment_gateway_timeout` and automatically retries the
authorization call once, using the same idempotency key so the customer
is never double-charged. If the retry also times out, the session is
marked `pending_manual_review` and the customer sees a "processing" state
rather than a hard failure. Sessions stuck in `pending_manual_review` for
more than 10 minutes page the sre on-call.

### Rate Limits

`/checkout/confirm` is rate limited to 20 requests per second per API key.
Requests beyond the limit receive `429 rate_limited` with a `Retry-After`
header.

## POST /checkout/cancel

Cancels a checkout session before confirmation. Returns `409 already_confirmed`
if the session has already moved to a confirmed state.

## Idempotency

All mutating endpoints require an `Idempotency-Key` header. Replaying the
same key within 24 hours returns the original response instead of
re-executing the operation. This is what allows `/checkout/confirm` to
safely retry once after a payment-gateway timeout without risking a
duplicate charge.

## Error Codes

| Code | HTTP Status | Meaning |
| --- | --- | --- |
| `invalid_cart` | 400 | Cart ID does not exist or is empty |
| `already_confirmed` | 409 | Session already confirmed, cannot cancel |
| `rate_limited` | 429 | Caller exceeded 20 req/s |
| `payment_gateway_timeout` | 504 | Payment gateway did not respond in 3000ms |

## Ownership

The checkout-api is owned by the api-team. This reference was last
updated on 2026-06-10. Access is restricted to the `backend`, `platform`,
and `sre` groups.
