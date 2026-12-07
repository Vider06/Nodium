from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    result = subprocess.run(
        ("git", "ls-files", "-z"), cwd=ROOT, check=True, capture_output=True,
    )
    files = [item for item in result.stdout.decode().split("\0") if item]
    php = any(path.endswith(".php") for path in files) or "composer.json" in files
    frontend = any(Path(path).name == "package.json" for path in files)
    outputs = {"php": str(php).lower(), "frontend": str(frontend).lower()}
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with Path(output_path).open("a", encoding="utf-8") as stream:
            for name, value in outputs.items():
                stream.write(f"{name}={value}\n")
    print(f"Detected components: {outputs}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
