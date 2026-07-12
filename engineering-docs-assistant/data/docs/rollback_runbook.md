---
title: Checkout API Rollback Runbook
owner: platform-team
service: checkout-api
timestamp: 2026-06-01T10:00:00Z
acl: sre,platform,release-managers
---

# Checkout API Rollback Runbook

## Overview

This runbook describes how on-call engineers roll back the `checkout-api`
service after a bad deployment. It applies to all environments (staging and
production) and assumes the service is deployed via the standard blue-green
pipeline described in the deployment ADR.

## When To Roll Back

Trigger a rollback if any of the following hold within 15 minutes of a
deploy completing:

- 5xx error rate exceeds 2% for more than 3 consecutive minutes.
- p99 latency exceeds 1500ms for more than 5 minutes.
- The `/checkout/confirm` endpoint returns elevated `502` responses.
- A Sev-1 or Sev-2 incident is declared that names the latest deploy as a
  suspected cause.

## Rollback Steps

1. Announce the rollback in `#checkout-incidents` and page the release
   manager on call.
2. Run `deploy-cli rollback checkout-api --to-previous` to shift the load
   balancer back to the last known-good blue/green target group. This
   completes in under 90 seconds because both target groups stay warm.
3. Confirm traffic has shifted by checking the `checkout-api` dashboard for
   the `active_target_group` gauge; it must read `previous`.
4. Verify error rate and p99 latency return to baseline within 5 minutes of
   the traffic shift.
5. Freeze further deploys to `checkout-api` by setting the `deploy_freeze`
   flag in the release-manager console until the root cause is understood.
6. File a rollback record in the incident tracker with the deploy SHA that
   was rolled back and the reason code.

## Rollback Verification Checklist

- [ ] Load balancer `active_target_group` gauge reads `previous`.
- [ ] Error rate is below 0.5% for 10 consecutive minutes.
- [ ] p99 latency is below 800ms for 10 consecutive minutes.
- [ ] Rollback record filed with deploy SHA and reason code.
- [ ] Deploy freeze flag confirmed set.

## Escalation

If the rollback command fails or traffic does not shift within 3 minutes,
escalate to the platform-team secondary on-call and manually update the
load balancer target group weights via the AWS console. Do not attempt a
second automated rollback while the first is in flight, since concurrent
rollbacks can leave the target group weights in an inconsistent state.

## Ownership

This runbook is owned by the platform-team and was last reviewed on
2026-06-01. Access is restricted to the `sre`, `platform`, and
`release-managers` groups because it documents production control-plane
actions.
