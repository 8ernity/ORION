# ORION — Reference Alignment and Originality Guardrails

**Version:** 0.2 · **Status:** Research-informed design, not a code-reuse plan · **Reviewed:** 2026-11-10

## Reference repositories

- [wshm — wshm-dev/wshm](https://github.com/wshm-dev/wshm) (Apache-2.0 license as presently shown on GitHub): repository operations and multi-interface service model.
- [ShipIT Forge — shipiit/forge](https://github.com/shipiit/forge) (MIT license as presently shown on GitHub): event-driven coding, CI repair, scanner-first review, skills and routines.
- [ShipIT Forge official docs](https://docs.shipiit.com/forge) · [wshm site](https://wshm.dev/).

**Caution:** Both projects change quickly; README/website descriptions may mix implemented behavior, planned roadmap and separately licensed features. Validate at a pinned commit, check tests and packaging, and review legal/hackathon conditions before any code import.

## Feature mapping (functional inspiration, not copied implementation)

| Domain | wshm reference | ShipIT Forge reference | ORION target | Priority |
|---|---|---|---|---|
| Event ingestion | Daemon, webhooks, polling | GitHub App/Action events | Verified event normalizer, durable queue and reconciliation | P0/P1 |
| Issue management | Auto-triage, labels, duplicates | Fix and triage skills/commands | Confidence-aware, explainable triage before verified repair | P1 |
| Issue-to-PR | Auto-fix workflow | Fix issue to tested PR | Independent test proof and draft PR | P0 |
| PR review | Risk analysis, review, health | In-diff inline review + security | Normalized findings, SHA-safe comments, review evidence | P0/P1 |
| CI repair | General automation | Owned-branch fix-and-retest | Bounded diagnose/patch/verify with stop behavior | P0 |
| Security | Review/security automation | Secrets, infrastructure, source scans + audit | Deterministic-first findings, distinct model provenance | P0/P1 |
| Queue | Merge-readiness/conflicts | Never merge/approve | Advisory priority/readiness and human merge decision | P1 |
| Automation | Daemon and schedules | Skills, cron/event/manual routines | Same durable task state for each trigger + tool-limited skill | P1 |
| Interaction | CLI/TUI/web dashboard | GitHub comments and CLI/Action | Web + authorized comment commands; CLI/TUI P2 | P1/P2 |
| Lifecycle artifacts | Backups, revert, exports | History docs and release notes | Compensating actions, encrypted backups, grounded docs | P1 |
| Models | Multi-provider and local | BYO providers, fallback, caching/cost | Tenant-approved routing, per-step usage and privacy guard | P1 |
| Multi-forge | GitHub/GitLab/Gitea/Azure DevOps | GitHub-native | GitHub V1, adapters P2 only after contract tests | P2 |

## Intentional choices ORION makes differently

1. **Never merge or approve automatically in V1.** wshm's merge queue is an inspiration for readiness ranking, not authority to write to protected branches.
2. **Verification is not a sentiment.** ORION requires reproducible test and scanner outputs and marks missing evidence as `BLOCKED|UNKNOWN`.
3. **One action/evidence ledger.** Triage, PR review, code repairs, routines and notification attempts share audit and idempotency contracts.
4. **Differentiate confirmed vs suggested findings.** A model assessment cannot impersonate a static scanner result.
5. **Safe compensation, not destructive rollback.** Prior ORION-owned comments/labels can be compensated when unchanged; coding changes go through a new PR.
6. **Brokers own credentials.** Model and sandbox tools cannot directly acquire installation keys, notification secrets or cloud admin privileges.

## Evaluation questions before choosing a dependency

- Does the feature actually exist in the pinned source, or only in marketing/roadmap?
- What license, NOTICE, attribution, transitive license and trademark restrictions apply?
- Does the dependency execute untrusted code or connect to private repos? What credential boundary does it use?
- Are the tool APIs and state model compatible with ORION's security architecture?
- Can the feature be tested offline with fixture repositories and malicious instructions?
- Would using pre-existing source violate a hackathon rule requiring new project code? Seek organizer guidance instead of assuming an open-source license overrides contest rules.

**Policy:** Prefer original adapters and behavioral tests. Architecture inspiration is acceptable; importing code requires a separate recorded ADR with explicit compliance and attribution review.
