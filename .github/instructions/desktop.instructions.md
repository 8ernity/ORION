---
applyTo: "apps/desktop/**"
---

# ORION Desktop (Tauri 2) Guidelines

- Frontend builds with Vite (`npm run build` -> `apps/desktop/dist`) and Rust backend lives under `apps/desktop/src-tauri/`.
- Preserve Tauri CSP restrictions (`object-src 'none'`, `frame-ancestors 'none'`) and deep-link pairing checks in `tauri.conf.json`.
- Run `npm run test --prefix apps/desktop` and `cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml --tests` after desktop changes.
