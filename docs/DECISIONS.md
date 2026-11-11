# Architecture Decision Records — ORION

**Purpose:** Record important choices so implementation agents do not silently change architecture or security expectations. `Accepted (design)` means the documentation adopts a direction, **not that the corresponding code exists**.

## ADR-001: GitHub App for repository automation

**Status:** Accepted (design)  
**Context:** A central automation product must operate on selected repositories without sharing a user's personal access token.  
**Decision:** Use GitHub App installations, per-repo grant checks, short-lived installation tokens via trusted broker. Use OAuth web login for human identity.  
**Consequences:** More setup and token management, but tighter scope and revocation. Requires endpoint-specific permission auditing.

## ADR-002: Python / LangGraph backend

**Status:** Accepted (design)  
**Context:** Need durable step execution, resumability, typed tools and human approval pauses.  
**Decision:** FastAPI + Python 3.12 + LangGraph checkpointer. One coordinator graph with specialist nodes.  
**Consequences:** Graph state and app task state must be reconciled. Side effects require a separate action ledger; graph checkpoint alone is insufficient for exactly-once external writes.

## ADR-003: PostgreSQL as authoritative state

**Status:** Accepted (design)  
**Decision:** PostgreSQL owns tasks, runs, policies, approvals, audit metadata; Redis only queue/broker; LangGraph checkpoints stored with run identity.  
**Consequences:** Durable DB transactions and lease reconciliation required; Redis loss must not erase tasks.

## ADR-004: Ephemeral sandbox isolation

**Status:** Accepted (design)  
**Decision:** Run customer code in per-run disposable, resource-limited, credential-free sandboxes; keep GitHub/model credentials in trusted brokers.  
**Consequences:** Local development Docker may validate behavior but should not be represented as hardened multi-tenant isolation. Evaluate VM-based isolation/managed provider before production.

## ADR-005: Policy engine outside model

**Status:** Accepted (design)  
**Decision:** Typed actions validated by deterministic broker with risk classes R0–R4; deny by default; exact-action approval; default no merge/deploy.  
**Consequences:** Apparent autonomy is deliberately limited by safe authorization. Tool additions require review and tests.

## ADR-006: Draft PR as default write outcome

**Status:** Accepted (design)  
**Decision:** Completed code changes are delivered as draft PRs, not direct default-branch commits. Reviews require evidence and enablement.  
**Consequences:** Human ownership of merge remains; extra GitHub steps but greatly reduced accidental damage.

## ADR-007: Evidence-based success criteria

**Status:** Accepted (design)  
**Decision:** Required checks must execute and pass; model self-assessment is supplementary. Explicit blocked/not-run states.  
**Consequences:** Some attractive demos may stop without a PR; this is preferable to false success.

## ADR-008: Multi-tenant architecture with constrained rollout

**Status:** Accepted (design)  
**Decision:** Data model and RBAC are tenant-aware from day one; rollout begins with controlled installation(s), then expands after security gates.  
**Consequences:** More careful data access and isolation; reduces expensive retrofit later.

## ADR-009: Unified orchestration over autonomous specialist swarms

**Status:** Accepted (design)  
**Decision:** Specialists are nodes or workflows sharing one tool broker and budget owner. No specialist gets credentials or independent policy authority.  
**Consequences:** Easier reproducibility, safety and cost measurement; optional parallel execution only after conflicts are managed.

## ADR-010: Live task evidence over black-box chain-of-thought

**Status:** Accepted (design)  
**Decision:** Show structured plans, commands, check outcomes, diffs, timestamps and audit decisions; do not require access to private model reasoning.  
**Consequences:** Trust is grounded in observable work while respecting privacy and model-specific constraints.

## Open decisions requiring deliberate review

| ID | Question | Default interim choice | Needed evidence |
|---|---|---|---|
| OPEN-01 | Which sandbox provider for production? | Adapter boundary; production writes disabled | Tenant isolation and egress tests, pricing, ops |
| OPEN-02 | Which LLM provider/models? | Configurable primary; no automatic external fallback | Tool use, structured output, privacy and cost eval |
| OPEN-03 | Celery vs different durable job engine? | Celery + Redis + Postgres lease ledger | Worker recovery and operations testing |
| OPEN-04 | Object storage deployment? | Private S3-compatible bucket | Storage region/retention, signed-URL controls |
| OPEN-05 | Supported languages/frameworks at beta? | Python + TypeScript fixtures first | Repeatable detection, check runner and sandbox image |
| OPEN-06 | Private repository data to model vendors? | Off until org admin explicitly opts in | Vendor data terms, control/evaluation |
| OPEN-07 | Actual retention/legal requirements? | Proposed short retention | Legal, user privacy and business requirements |
| OPEN-08 | Public source license / commercial model? | Undecided; no license implied | Team ownership, hackathon rules, third-party licenses |

## ADR change process

When changing a choice, create a new numbered ADR with motivation, alternatives, security effect, migration plan and tests. Update referenced docs and contracts in the same PR. Never change a security design decision only because an AI coding agent finds its implementation inconvenient.

## ADR-011: Borrow repository-operations patterns, not implementation identity

**Decision:** Expand ORION with issue triage, PR health, readiness ranking, incremental sync, backup/revert and operator interfaces informed by wshm. Preserve ORION's own policy, task, run and evidence contracts. **Reason:** full repo operations are valuable but must not bypass autonomous-code safety boundaries. **Status:** Accepted as design scope, not implemented.

## ADR-012: Deterministic scanners before model review

**Decision:** Run supported secrets/source/IaC/dependency scanners on immutable SHA and normalize findings before LLM-assisted review; preserve scanner/model provenance. **Reason:** reduce unnecessary model calls and prevent fabricated deterministic findings. **Status:** Accepted.

## ADR-013: Merge readiness is advisory; no autonomous merge

**Decision:** Expose readiness ranking and conflict detection; do not ship any `merge`/`approve` tool in V1. **Reason:** ORION should separate diagnosis and code proposal from irreversible repository authority. **Status:** Accepted; reconsider only with new threat model and release gate.

## ADR-014: Versioned skills, one event/cron/manual routine runtime

**Decision:** Skills grant only a *subset* of server policy and run via the same stateful scheduler regardless of trigger. **Reason:** avoids unbounded nested agents and inconsistent authorization. **Status:** Accepted.

## ADR-015: GitHub first, forge adapter later

**Decision:** Normalize issue/PR/check metadata behind a provider abstraction but implement GitHub in V1; other forges are P2. **Reason:** provider permission semantics differ; compatibility is a verified feature, not a type-alias trick. **Status:** Accepted.

## ADR-016: Revert via compensated actions, not history mutation

**Decision:** Journal every ORION-owned external write and implement checked compensating actions for eligible comments/labels. Git/code changes require new PRs. **Reason:** users may have modified state after an agent action. **Status:** Accepted.

## ADR-017: Reference license and hackathon compliance

**Decision:** Do not copy code from wshm (Apache-2.0) or ShipIT Forge (MIT) without review of license and third-party notices, attribution, redistribution obligations and hackathon rules. Taking design inspiration alone requires no code import. **Status:** Accepted.
