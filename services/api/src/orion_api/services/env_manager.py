"""Environment and configuration persistence utilities for ORION."""

from __future__ import annotations

import os
from pathlib import Path

from orion_api.config import get_settings


def update_env_file(key_values: dict[str, str]) -> None:
    """Updates key-value pairs in the .env file, os.environ, and clears cached settings."""
    env_path = Path(".env")
    lines: list[str] = []
    existing_keys: set[str] = set()

    if env_path.exists():
        with open(env_path, "r", encoding="utf-8") as f:
            lines = f.readlines()

    updated_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k, _ = stripped.split("=", 1)
            k = k.strip()
            if k in key_values:
                updated_lines.append(f"{k}={key_values[k]}\n")
                existing_keys.add(k)
                continue
        updated_lines.append(line)

    # Append any new keys
    for k, v in key_values.items():
        if k not in existing_keys:
            updated_lines.append(f"{k}={v}\n")

    with open(env_path, "w", encoding="utf-8") as f:
        f.writelines(updated_lines)

    # Also update apps/web/.env.local for Next.js if frontend directory is present
    web_dir = Path("apps/web")
    if web_dir.is_dir():
        web_env_path = web_dir / ".env.local"
        web_updates: dict[str, str] = {}
        if "SUPABASE_URL" in key_values:
            web_updates["NEXT_PUBLIC_SUPABASE_URL"] = key_values["SUPABASE_URL"]
        if "SUPABASE_ANON_KEY" in key_values:
            web_updates["NEXT_PUBLIC_SUPABASE_ANON_KEY"] = key_values["SUPABASE_ANON_KEY"]
        if web_updates:
            w_lines: list[str] = []
            w_keys: set[str] = set()
            if web_env_path.exists():
                with open(web_env_path, "r", encoding="utf-8") as wf:
                    w_lines = wf.readlines()
            w_updated: list[str] = []
            for wline in w_lines:
                wstripped = wline.strip()
                if wstripped and not wstripped.startswith("#") and "=" in wstripped:
                    wk, _ = wstripped.split("=", 1)
                    wk = wk.strip()
                    if wk in web_updates:
                        w_updated.append(f"{wk}={web_updates[wk]}\n")
                        w_keys.add(wk)
                        continue
                w_updated.append(wline)
            for wk, wv in web_updates.items():
                if wk not in w_keys:
                    w_updated.append(f"{wk}={wv}\n")
            with open(web_env_path, "w", encoding="utf-8") as wf:
                wf.writelines(w_updated)

    # Update current os.environ and clear cached settings
    for k, v in key_values.items():
        os.environ[k] = v

    get_settings.cache_clear()
