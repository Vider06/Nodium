from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run(name: str, command: list[str]) -> int:
    print(f"\n## {name}\n$ {' '.join(command)}", flush=True)
    result = subprocess.run(command, cwd=ROOT, check=False)
    print(f"[{'PASS' if result.returncode == 0 else 'FAIL'}] {name}", flush=True)
    return result.returncode


def tracked_python_files() -> list[str]:
    result = subprocess.run(
        ("git", "ls-files", "-z", "*.py"), cwd=ROOT, check=True, capture_output=True,
    )
    return sorted(item for item in result.stdout.decode().split("\0") if item)


def main() -> int:
    files = tracked_python_files()
    if not files:
        print("No tracked Python files; nothing to validate.")
        return 0
    failures = 0
    failures |= run(
        "Compile all tracked Python files",
        [sys.executable, "-m", "compileall", "-q", *files],
    )
    failures |= run(
        "Python correctness with Ruff",
        ["ruff", "check", "--select", "E9,F", "--target-version", "py313", "--output-format=github", *files],
    )
    tests = ROOT / "scripts" / "ci" / "tests"
    if tests.is_dir() and any(tests.glob("test_*.py")):
        failures |= run(
            "Python unit tests",
            [sys.executable, "-m", "unittest", "discover", "-s", "scripts/ci/tests", "-p", "test_*.py"],
        )
    else:
        print("[SKIP] Python unit tests: no test files found")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
