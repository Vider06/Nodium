from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MINIMUM_PHP = (8, 5, 13)


def run(name: str, command: list[str]) -> int:
    print(f"\n## {name}\n$ {' '.join(command)}", flush=True)
    result = subprocess.run(command, cwd=ROOT, check=False)
    print(f"[{'PASS' if result.returncode == 0 else 'FAIL'}] {name}", flush=True)
    return result.returncode


def version_tuple(value: str) -> tuple[int, int, int]:
    match = re.match(r"^(\d+)\.(\d+)\.(\d+)", value)
    if not match:
        raise ValueError(f"Unrecognized PHP version: {value}")
    return tuple(int(part) for part in match.groups())


def main() -> int:
    manifest = ROOT / "composer.json"
    php_files = sorted(
        path for path in ROOT.rglob("*.php")
        if not {"vendor", ".git", "node_modules"}.intersection(path.parts)
    )
    if not manifest.is_file() and not php_files:
        print("No PHP source or Composer manifest found; PHP checks are not applicable.")
        return 0
    if not shutil.which("php"):
        print("PHP source exists but PHP CLI is not installed.", file=sys.stderr)
        return 1

    version = subprocess.run(
        ["php", "-r", "echo PHP_VERSION;"], cwd=ROOT, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    if version_tuple(version) < MINIMUM_PHP:
        print(
            f"PHP {version} is below the security baseline 8.5.13. "
            "PHP2Shell is fixed in 8.5.12; CVE-2026-115560 requires 8.5.13.",
            file=sys.stderr,
        )
        return 1
    print(f"[PASS] PHP security baseline: {version} (minimum 8.5.13)")

    failures = 0
    for path in php_files:
        failures |= run(
            f"PHP syntax: {path.relative_to(ROOT)}",
            ["php", "-l", str(path.relative_to(ROOT))],
        )
    if not manifest.is_file():
        return 1 if failures else 0
    if not shutil.which("composer"):
        print("composer.json exists but Composer is unavailable.", file=sys.stderr)
        return 1

    failures |= run("Composer manifest validation", ["composer", "validate", "--strict"])
    if not (ROOT / "composer.lock").is_file():
        print("composer.json exists without composer.lock; commit the lockfile.", file=sys.stderr)
        return 1
    failures |= run(
        "Install locked Composer dependencies",
        ["composer", "install", "--no-interaction", "--prefer-dist", "--no-progress"],
    )
    failures |= run("Composer security audit", ["composer", "audit", "--locked"])

    data = json.loads(manifest.read_text(encoding="utf-8"))
    scripts = data.get("scripts", {})
    vendor_bin = ROOT / "vendor" / "bin"
    if isinstance(scripts, dict) and "test" in scripts:
        failures |= run(
            "Composer test script",
            ["composer", "run-script", "test", "--no-interaction"],
        )
    elif (vendor_bin / "phpunit").is_file():
        failures |= run("PHPUnit", [str(vendor_bin / "phpunit")])
    elif any((ROOT / name).is_file() for name in ("phpunit.xml", "phpunit.xml.dist")):
        print("PHPUnit config exists but PHPUnit is not installed.", file=sys.stderr)
        failures |= 1
    else:
        print("[SKIP] PHPUnit: no test runner/configuration declared")

    if any((ROOT / name).is_file() for name in ("phpstan.neon", "phpstan.neon.dist")):
        phpstan = vendor_bin / "phpstan"
        if phpstan.is_file():
            failures |= run("PHPStan", [str(phpstan), "analyse", "--no-progress"])
        else:
            print("PHPStan config exists but PHPStan is not installed.", file=sys.stderr)
            failures |= 1
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
