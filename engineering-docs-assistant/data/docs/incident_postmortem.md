---
title: Incident Postmortem - Checkout API Elevated 504s
owner: sre-team
service: checkout-api
timestamp: 2026-06-18T08:30:00Z
acl: sre,platform,security
---

# Incident Postmortem: Checkout API Elevated 504s (2026-06-17)

## Summary

On 2026-06-17 between 22:04 and 22:41 UTC, `checkout-api` served elevated
`504 payment_gateway_timeout` responses to approximately 6% of
`/checkout/confirm` requests. The incident was classified Sev-2. No
customers were double-charged because the idempotency key retry behavior
worked as designed.

## Timeline

- 22:04 UTC: Deploy of `checkout-api` build `a91f3c2` completes via the
  blue-green pipeline.
- 22:06 UTC: Error-rate alarm fires for `504 payment_gateway_timeout`.
- 22:09 UTC: On-call SRE declares Sev-2 and pages platform-team.
- 22:14 UTC: Investigation shows the new build reduced the payment
  gateway client timeout from 3000ms to 800ms, well below the gateway's
  observed p95 latency of 1200ms.
- 22:20 UTC: Rollback initiated per the checkout-api rollback runbook.
- 22:22 UTC: Traffic shifted back to the previous blue-green target group.
- 22:41 UTC: Error rate returns to baseline; incident resolved.

## Root Cause

A configuration change in build `a91f3c2` lowered the payment-gateway
client timeout from 3000ms to 800ms. This was an unintended side effect
of a config refactor that collapsed several per-client timeout defaults
into one shared constant. The shared constant was tuned for an internal
service with much lower latency, not the external payment gateway.

## Mitigation

- Immediate: rolled back to the previous deploy using
  `deploy-cli rollback checkout-api --to-previous`, restoring the 3000ms
  timeout and returning error rates to baseline within 21 minutes of
  detection.
- Follow-up: added a dedicated `payment_gateway_timeout_ms` config key
  that cannot be overridden by the shared per-client timeout default.
- Follow-up: added an alert that fires if any client timeout config for
  `checkout-api` changes by more than 25% between deploys.

## Impact

Approximately 6% of `/checkout/confirm` requests during the 37-minute
window received a `504 payment_gateway_timeout`. Because of the
idempotency-key retry behavior documented in the API reference, zero
customers were double-charged; affected checkouts either succeeded on
retry or were correctly marked `pending_manual_review`.

## Action Items

1. Add the dedicated `payment_gateway_timeout_ms` config key (owner:
   api-team, done 2026-06-20).
2. Add a config-drift alert for per-client timeouts (owner: sre-team,
   done 2026-06-22).
3. Add a pre-deploy config diff check to the deployment pipeline (owner:
   architecture-team, tracked separately).

## Ownership

This postmortem is owned by the sre-team. Because it references internal
timeout tuning and incident response details, access is restricted to the
`sre`, `platform`, and `security` groups.
