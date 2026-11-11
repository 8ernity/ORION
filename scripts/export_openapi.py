"""Exports OpenAPI schema from the FastAPI app to contracts/web clients."""

import json
import sys
from pathlib import Path

# Ensure local package sources are on sys.path
ROOT = Path(__file__).resolve().parent.parent
for pkg_path in [
    ROOT / "packages" / "contracts" / "src",
    ROOT / "packages" / "policy" / "src",
    ROOT / "services" / "api" / "src",
    ROOT / "services" / "orchestrator" / "src",
    ROOT / "services" / "worker" / "src",
]:
    if str(pkg_path) not in sys.path:
        sys.path.insert(0, str(pkg_path))

from orion_api.main import create_app  # noqa: E402


def export_openapi() -> None:
    app = create_app()
    openapi_schema = app.openapi()

    out_dir = ROOT / "packages" / "contracts" / "generated"
    out_dir.mkdir(parents=True, exist_ok=True)

    out_file = out_dir / "openapi.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(openapi_schema, f, indent=2)

    print(f"Exported OpenAPI schema to {out_file.resolve()}")


if __name__ == "__main__":
    export_openapi()
