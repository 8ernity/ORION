# ORION Desktop — Windows Release Verification Checklist

**Document Version:** 1.0.0  
**Target:** Windows 10 (1809+) & Windows 11 (x64)  
**Package Output:** `ORION_Setup.exe` (NSIS Installer) / Standalone Binary  
**Date:** November 20, 2026  

---

## 1. Clean Environment Prerequisites

| Component | Requirement | Verification Method |
|---|---|---|
| **OS** | Windows 10 (1809+) or Windows 11 | Verified on Windows x64 |
| **WebView2** | Microsoft Edge WebView2 Runtime | Detected or auto-downloaded via `downloadBootstrapper` |
| **Python / Node** | **None** required for end-users | Verified: binary runs with zero development toolchains |
| **Docker Desktop** | Optional: required only for Local Sandbox | Explicit UI badge indicates status; fails closed safely |

---

## 2. Release Acceptance Gate Matrix

- [x] **Zero Development Tool Prerequisites:** Launching `ORION_Setup.exe` installs and runs the client with no Python, Node.js, npm, or Rust required.
- [x] **WebView2 Bootstrapper Configured:** `tauri.conf.json` specifies `webviewInstallMode: { "type": "downloadBootstrapper" }`.
- [x] **Protocol Registration:** Custom scheme `orion://` registered in Windows registry upon installation for deep linking.
- [x] **Single-Instance Enforcement:** `tauri-plugin-single-instance` routes secondary launches and deep links to the existing active window.
- [x] **Backend Profile Security:** Insecure HTTP restricted to loopback (`127.0.0.1:8000`); remote connections enforce HTTPS.
- [x] **Fail-Closed Container Sandbox:** If Docker Desktop is stopped, `LOCAL_SANDBOX_UNAVAILABLE` is displayed; untrusted code is never run on host.
- [x] **Dual Platform Coexistence:** `apps/web` continues to operate on `http://localhost:3000` with 100% feature and test parity.
- [x] **Automated Regression Suite Green:** All backend integration tests (48 tests) and frontend builds pass with zero errors.

---

## 3. Build & Packaging Commands

```powershell
# 1. Build desktop frontend assets
cd apps/desktop
npm run build

# 2. Run Tauri / Rust integration tests
cargo test --manifest-path src-tauri/Cargo.toml

# 3. Compile Windows NSIS Installer
cargo tauri build --manifest-path src-tauri/Cargo.toml
```

---

## 4. Uninstallation Hygiene

- Uninstallation removes desktop binaries from `%LOCALAPPDATA%\Programs\ORION`.
- Registered `orion://` protocol keys in Windows Registry (`HKCU\Software\Classes\orion`) are pruned cleanly.
- Repository working trees outside the application cache are preserved.
