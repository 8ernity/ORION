# ORION Landing (`apps/landing`)

Standalone Next.js App Router marketing site for ORION, decoupled from the control-plane dashboard (`apps/web`).

## Local Development

```bash
npm install
npm run dev
```

## Deploy to Vercel

1. **Git integration (recommended):**
   - In Vercel, create a **New Project** pointing to this repository.
   - Set **Root Directory** to `apps/landing`.
   - Framework Preset: **Next.js**.
   - Optional env var: `NEXT_PUBLIC_ORION_APP_URL` (defaults to `http://localhost:3000`) for "Sign in" / "Launch app" / "Open in browser" links.
   - Click **Deploy**.
2. **Vercel CLI:**
   ```bash
   cd apps/landing
   npx vercel --prod
   ```
