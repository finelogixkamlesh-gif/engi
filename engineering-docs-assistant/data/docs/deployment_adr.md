---
title: ADR-014 Blue-Green Deployment for the Deployment Platform
owner: architecture-team
service: deployment-platform
timestamp: 2026-05-15T09:00:00Z
acl: architects,platform,release-managers
---

# ADR-014: Blue-Green Deployment for the Deployment Platform

## Status

Accepted on 2026-05-15 by the architecture-team.

## Context

The deployment-platform previously used in-place rolling deploys for all
services, including `checkout-api`. Rolling deploys required 8-12 minutes
to fully roll out and, more importantly, offered no fast path to revert:
a bad rolling deploy had to be rolled forward with a fix or manually
reverted host-by-host, which took 20+ minutes and caused two Sev-2
incidents in Q1 2026.

## Decision

We adopted a blue-green deployment model for all tier-1 services. Each
service keeps two identical target groups ("blue" and "green"). At any
time, one target group is active and receiving production traffic while
the other is idle but kept warm with the previous release. A deploy works
as follows:

1. The new artifact is deployed to the idle target group.
2. Health checks must pass on 100% of instances in the idle group before
   traffic shifting begins.
3. Traffic is shifted from the active group to the idle group using a
   linear ramp over 5 minutes (10% steps).
4. If error-rate or latency alarms fire during the ramp, traffic
   automatically shifts back to the previously active group within 30
   seconds.
5. Once the ramp completes, the previously active group is kept warm for
   2 hours as the rollback target before being recycled.

## Why Blue-Green Over Canary

We considered canary deployments but rejected them for tier-1 services
for two reasons: canary requires request-level traffic splitting
infrastructure we do not yet operate, and canary rollback still requires
redeploying the canary population rather than an instant load-balancer
switch. Blue-green gives us a rollback time of under 90 seconds because
the previous target group is already warm, which directly enables the
fast-rollback procedure used by `checkout-api`.

## Consequences

- Positive: rollback time dropped from 20+ minutes to under 90 seconds.
- Positive: deploys are safer because the idle group is fully validated
  by health checks before receiving any production traffic.
- Negative: running two warm target groups doubles idle compute cost for
  the 2-hour warm-keep window after every deploy.
- Negative: stateful services that cannot run two live schema versions
  simultaneously need an additional migration strategy, tracked
  separately in ADR-016.

## Ownership

This decision is owned by the architecture-team. Questions about the
deployment-platform's blue-green implementation should go to the
architecture-team or the platform-team, who jointly maintain the
`deploy-cli` tooling referenced in the checkout-api rollback runbook.
Access to this ADR is restricted to the `architects`, `platform`, and
`release-managers` groups.
