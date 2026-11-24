# Phase 17.2.11 Orchestration Reliability & Multi-Agent Audit

**Audit Target:** Terra AI / Terra Trace  
**Auditor:** Multi-Agent Systems Researcher & Principal Software Architect  
**Date:** November 21, 2026  
**Status:** **PASSED / AUDITABLE END-TO-END WORKFLOWS**

---

## 1. Multi-Agent Pipeline Coordination

Terra AI replaces unconstrained single-prompt generation with a staged, auditable multi-agent pipeline:

```
[User Query + Barcode]
          |
          v
[QueryNormalizer] ──> [DomainRouter] ──> [AdaptiveRetrieval]
                                                 |
                                                 v
[AnswerPublisher] <── [PolicyGate] <── [Critic] <── [Synthesizer]
        |
        v
[Grounded Answer OR Safe Fallback]
```

### 1.1 Agent Responsibilities & Boundaries
1. **QueryNormalizer:** Cleanses text, detects languages (Vietnamese, English, etc.), standardizes barcode formats.
2. **DomainRouter:** Assigns queries to regulatory domains (pharmaceutical, dietary supplement, cosmetics, food safety).
3. **AdaptiveRetrievalEngine:** Selects optimal search strategy and scopes candidate retrieval by tenant.
4. **GroundedSynthesizer:** Generates candidate claims strictly grounded in retrieved evidence excerpts.
5. **CriticAgent (Veto Power):** Adversarially challenges synthesized claims against retrieved evidence; holds unconditional veto authority over publication.
6. **PolicyGateEngine:** Deterministic, code-level rule engine executing citation, identifier, temporal, and scope checks.
7. **AnswerPublisherService:** Bridges all components, authorizes release via pure function `authorize_publication()`, logs HMAC audit trail, and generates safe fallback on rejection.

---

## 2. Failure Mode & Edge Case Handling

The orchestration pipeline was evaluated against critical execution edge cases:

| Failure Mode | Injected Scenario | System Behavior | Audited Outcome |
| :--- | :--- | :--- | :--- |
| **Missing Inputs** | Empty query or null barcode | Early principled abstention triggered | `match_status=INSUFFICIENT_EVIDENCE`, confidence $\le 0.20$ |
| **Invalid Inputs** | Malformed barcode (e.g. `!@#$`) | Normalizer flags invalid syntax | Routes to clarification or safe fallback |
| **Provider Failure** | LLM timeout or 503 error | Circuit breaker triggers; fallback provider activated | Request completes via deterministic fallback |
| **Database Failure** | DB socket closed or connection timeout | Fail-closed policy triggers | `DatabaseConnectionError` caught; `SAFE_FALLBACK_ADVISORY` emitted |
| **Partial Execution** | Synthesizer succeeds, Verifier crashes | Fail-closed default in `authorize_publication` | `authorized=False, verdict=SYSTEM_ERROR` |
| **Duplicate Requests** | Same request submitted concurrently | Row-level advisory locking (`pg_advisory_xact_lock`) | Requests serialized without race conditions |
| **Policy Rejection** | Hallucinated claim without citation | PolicyGate rejects with `UNSUPPORTED_CLAIM` | Release blocked; fallback advisory delivered |

---

## 3. Auditable Outcome Guarantee

Every request submitted to `AnswerPublisherService.publish_answer()` produces a strictly structured `PublishResponse` guaranteeing:
1. `audit_event_id`: A unique, tamper-evident tracking identifier.
2. `authorization`: Detailed diagnostics containing gate decision, recommendation, critic verdict, and explicit rejection reasons.
3. Zero silent failures: Errors never result in empty or partially exposed responses.
