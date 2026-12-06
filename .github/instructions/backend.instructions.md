---
applyTo: "services/**,packages/**,tests/**"
---

# ORION Backend & Policy Guidelines

- Use `uv run` for all Python commands (`pytest`, `mypy`, `ruff`, `alembic`). Never use bare system `pip`.
- Preserve deterministic path containment and secret scrubbing in sandbox adapters (`services/worker/` and `services/orchestrator/`).
- Enforce SSRF validation on outbound model/webhook URLs and dual CSRF/cookie validation on mutating API routes (`services/api/`).
- Keep Alembic migrations reversible (`upgrade head` -> `downgrade base` -> `upgrade head`).
- Update `tests/` with regression tests when fixing agent runtime, security scanner, policy broker, or CI repair bugs.
