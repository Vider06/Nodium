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
    for name, command in [
        ("Compile all tracked Python files", [sys.executable, "-m", "compileall", "-q", *files]),
        ("Ruff lint", ["ruff", "check", *files]),
        ("Ruff formatting", ["ruff", "format", "--check", *files]),
        ("Mypy strict type checking", ["mypy", "--strict", "scripts/ci"]),
    ]:
        failures |= run(name, command)
    tests = ROOT / "scripts" / "ci" / "tests"
    if tests.is_dir() and any(tests.glob("test_*.py")):
        failures |= run(
            "Python unit tests",
            [sys.executable, "-m", "pytest", "-q", "scripts/ci/tests"],
        )
    else:
        print("[SKIP] Python unit tests: no test files found")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
