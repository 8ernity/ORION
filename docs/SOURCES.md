# Reference Sources & Implementation Caveats

**Checked:** 2026-11-10. These links support technology/security guidance, not claims that ORION has been built, deployed or approved by an organizer. Verify versions and current feature support at coding time.

## GitHub Apps and webhooks

- [GitHub Docs — Validating webhook deliveries](https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries): `X-Hub-Signature-256`, raw payload HMAC-SHA256 and constant-time comparison.
- [GitHub Docs — Best practices for using webhooks](https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks): respond within the documented webhook window, queue processing, deduplicate via `X-GitHub-Delivery`.
- [GitHub Docs — Using webhooks with GitHub Apps](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/using-webhooks-with-github-apps): App webhook event subscriptions and securing webhooks.
- [GitHub Docs — GitHub Apps overview](https://docs.github.com/en/apps/overview): installation and permission model. Confirm specific endpoint scopes as the APIs evolve.

## Agent state and recovery

- [LangGraph — Persistence](https://docs.langchain.com/oss/python/langgraph/persistence): checkpoint-backed thread state, durable execution and recovery.
- [LangGraph — Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts): pausing graph execution and resuming after human input.
- [LangGraph API Reference — Checkpoints](https://langchain-ai.github.io/langgraph/reference/checkpoints/): checkpoint storage interfaces and state concepts.

**Implementation warning:** A persisted graph can still repeat external side effects on replay. ORION therefore specifies an action ledger and provider reconciliation in addition to graph checkpoints.

## Security and agent permissions

- [OWASP — AI Agent Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/AI_Agent_Security_Cheat_Sheet.html): least privilege, tool validation, memory isolation, bounded execution, logging and human oversight.
- [OWASP — LLM Prompt Injection Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html): lower-trust external data, tool-argument enforcement and approval boundaries.
- [OWASP — AI Agent and MCP Security](https://owasp.github.io/DevSecOpsGuideline/2-Process/2-2-Develop/2-2-5-AI-Agent-and-MCP-Security/): prompt/tool poisoning, high-risk developer-agent tools and egress restrictions.
- [OWASP — AI/LLM Security Testing](https://owasp.github.io/DevSecOpsGuideline/2-Process/2-4-Test/2-4-6-AI-LLM-Application-Security-Testing/): testing prompt injection, unauthorized tool use, exfiltration, sandboxing and cost abuse.

## Optional implementation options (evaluate before choosing)

- [OpenHands](https://github.com/All-Hands-AI/OpenHands): coding-agent techniques and sandbox patterns; assess current SDK/licensing and fit.
- [Daytona Docs](https://www.daytona.com/docs): managed sandbox lifecycle options; validate access controls, pricing and egress support.
- [OpenTelemetry Docs](https://opentelemetry.io/docs/): instrumentation guidance and trace context.

## Hackathon caution

The project concept may be relevant to autonomous-agent or AI-builder competitions, but eligibility depends on the actual track, rules, submission period, project originality and prior-code restrictions. **This pack does not assert that either hackathon permits code reuse.** Treat contest compliance as a separate checklist before implementation and submission.

## Direct architectural inspiration reviewed on 2026-11-10

- **wshm repository:** https://github.com/wshm-dev/wshm — self-hosted repository operations, triage, PR analysis/readiness, conflict detection, sync daemon, CLI/TUI, backups and revert; source currently advertises an Apache-2.0 license. Product descriptions and OSS/Pro/Enterprise boundaries can evolve; revalidate the exact version before code reuse.
- **wshm website:** https://wshm.dev/ — higher-level capability presentation. Use repository source and license of a pinned commit for legal and functional claims.
- **ShipIT Forge repository:** https://github.com/shipiit/forge — issue fix to PR, CI repair, deterministic scanners, whole-repo audit, comment commands, skills/routines, BYO-model and per-run usage/cost reporting; source advertises an MIT license. Distinguish implemented README features from planned roadmap items when assessing reuse.
- **ShipIT Forge documentation:** https://docs.shipiit.com/forge — describes deterministic scanners, explicit tool allowlists, self-hosting, routine triggers and the policy of never auto-merging or approving.

**Method:** ORION requirements are independently specified functional behavior informed by public documentation. They are not copied code, not claims of ORION implementation, and not a declaration that identical features already exist or are authorized for a particular competition. Pin commits and review transitive licenses before importing anything.
