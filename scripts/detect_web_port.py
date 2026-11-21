"""Detect Web port for ORION (backward compatibility wrapper for detect_ports.py)."""

import subprocess
import sys

if __name__ == "__main__":
    result = subprocess.run(
        [sys.executable, "scripts/detect_ports.py", "--web-only"],
        capture_output=True,
        text=True,
        check=True,
    )
    print(result.stdout.strip())
