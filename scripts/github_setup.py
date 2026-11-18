"""Print a one-time administrator setup link on the ORION server console."""

import argparse
import sys
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services/api/src"))

from orion_api.config import get_settings  # noqa: E402
from orion_api.services.github_configuration import configured  # noqa: E402
from orion_api.services.github_setup_store import issue_setup_token, load_credentials  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--open",
        action="store_true",
        help="Open the appropriate onboarding page in the server owner's browser.",
    )
    args = parser.parse_args()
    settings = get_settings()
    if load_credentials() or configured(settings.github_app_id) or configured(settings.github_client_secret):
        print("GitHub App credentials already exist. Open Integrations to connect your account.")
        if args.open:
            webbrowser.open(f"{settings.web_base_url.rstrip('/')}/integrations")
        return
    token = issue_setup_token()
    print("Administrator only: open this private link within one hour. Do not share it.")
    url = f"{settings.web_base_url.rstrip('/')}/setup/github#token={token}"
    print(url)
    print("Already created an App? Choose 'Use existing App'. Otherwise choose 'Create new App'.")
    print("ORION stores credentials securely; no .env edit is needed.")
    if args.open:
        webbrowser.open(url)


if __name__ == "__main__":
    main()
