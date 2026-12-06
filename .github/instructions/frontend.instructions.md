---
applyTo: "apps/web/**,apps/landing/**"
---

# ORION Web & Landing Guidelines

- Both `apps/web` and `apps/landing` run Next.js 16 (`--webpack`) with React 19 and Tailwind CSS 4.
- Keep `eslint src --max-warnings=0` and `tsc --noEmit` strictly clean (no `any`, unused imports, or `<img>` warnings where Next `<Image>` is expected unless `images.unoptimized` applies).
- Never render fabricated agent tool logs, fake diffs, or hardcoded test passes in production workspace views (`apps/web`). All execution data must come from real backend endpoints (`services/api`).
- Keep `apps/landing` standalone with zero imports from `apps/web`.
