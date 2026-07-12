# Trace Report

Embedding backend: `sklearn-tfidf` | Reranker backend: `fallback-freshness`

## Question

How do we roll back checkout-api after a bad deploy?

## Filters

- service: `checkout-api`
- groups: `sre`
- retrieval mode: `hybrid`

## Retrieved Chunks (pre-rerank order)

1. `rollback_runbook::s0`
2. `rollback_runbook::s2`
3. `api_reference::s4`
4. `incident_postmortem::s3`
5. `api_reference::s6`

## Rerank Order

1. `rollback_runbook::s0`
2. `rollback_runbook::s2`
3. `incident_postmortem::s3`
4. `api_reference::s4`
5. `api_reference::s6`

## Final Answer

This runbook describes how on-call engineers roll back the `checkout-api` service after a bad deployment. [rollback_runbook:rollback_runbook::s0] Run `deploy-cli rollback checkout-api --to-previous` to shift the load balancer back to the last known-good blue/green target group. [rollback_runbook:rollback_runbook::s2] - Immediate: rolled back to the previous deploy using `deploy-cli rollback checkout-api --to-previous`, restoring the 3000ms timeout and returning error rates to baseline within 21 minutes of detection. [incident_postmortem:incident_postmortem::s3] Freeze further deploys to `checkout-api` by setting the `deploy_freeze` flag in the release-manager console until the root cause is understood. [rollback_runbook:rollback_runbook::s2]

## Citations

- `rollback_runbook:rollback_runbook::s0`
- `rollback_runbook:rollback_runbook::s2`
- `incident_postmortem:incident_postmortem::s3`

## Improvement Idea (Baseline vs Tuned Retrieval)

Measured on a *different*, harder question to make the improvement visible: "What was the root cause of the checkout-api incident on 2026-06-17?" asked with an ACL group unauthorized for the document that actually answers it.

- Baseline (`vector-only, top-1, no grounding check`): confidently returns chunk `api_reference::s8` from doc `api_reference` as the answer (1 citation), even though it does not actually address the question -- no grounding check exists to catch this.
- Tuned (`hybrid + rerank + grounded generation`): correctly **refuses** (refused=True, 0 citations) because the lexical-grounding check finds no authorized chunk that actually shares the question's distinctive terms.

**Measurable improvement:** the tuned pipeline eliminates a fabricated-but-cited answer and replaces it with an honest refusal -- this is the "refusal works for unauthorized ACL" improvement.

**Next improvement to try:** swap the hashing/TF-IDF embedding fallback for the real `all-MiniLM-L6-v2` sentence-transformers model (install it and re-run `index`) to sharpen vector recall on paraphrased questions that share few exact keywords with the source text, which the BM25 side of hybrid retrieval cannot help with.
