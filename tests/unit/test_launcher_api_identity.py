import io
import json
import urllib.request
from pathlib import Path

from scripts.detect_ports import is_orion_api


def test_launcher_only_reuses_an_api_with_orions_current_routes(monkeypatch):
    schema_path = Path(__file__).resolve().parents[2] / "packages/contracts/generated/openapi.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))

    def respond(request, timeout):
        assert request.full_url == "http://127.0.0.1:8001/openapi.json"
        response = io.BytesIO(json.dumps(schema).encode())
        response.status = 200
        return response

    monkeypatch.setattr(urllib.request, "urlopen", respond)
    assert is_orion_api(8001)
    del schema["paths"]["/api/v1/security/monitoring/status"]
    assert not is_orion_api(8001)
    schema = {"status": "ok"}
    assert not is_orion_api(8001)
