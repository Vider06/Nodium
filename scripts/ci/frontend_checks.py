from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def run(name: str, command: list[str]) -> int:
    print(f"\n## {name}\n$ {' '.join(command)}", flush=True)
    result = subprocess.run(command, cwd=ROOT, check=False)
    print(f"[{'PASS' if result.returncode == 0 else 'FAIL'}] {name}", flush=True)
    return result.returncode


def package_manager(package: dict[str, Any], directory: Path = ROOT) -> str:
    declared = package.get("packageManager")
    if isinstance(declared, str):
        manager = declared.split("@", maxsplit=1)[0].lower()
        if manager in {"npm", "pnpm", "yarn"}:
            return manager
        raise ValueError(f"Unsupported packageManager: {declared}")
    lockfiles = {
        "npm": ("package-lock.json", "npm-shrinkwrap.json"),
        "pnpm": ("pnpm-lock.yaml",),
        "yarn": ("yarn.lock",),
    }
    found = [
        name for name, candidates in lockfiles.items()
        if any((directory / candidate).is_file() for candidate in candidates)
    ]
    if len(found) != 1:
        raise ValueError(
            "Expected exactly one JS lockfile (npm, pnpm or yarn); "
            f"detected: {', '.join(found) or 'none'}"
        )
    return found[0]


def main() -> int:
    manifest = ROOT / "package.json"
    if not manifest.is_file():
        print("No root package.json found; frontend checks are not applicable.")
        return 0
    if not shutil.which("node") or not shutil.which("corepack"):
        print("Node.js and Corepack are required.", file=sys.stderr)
        return 1

    package = json.loads(manifest.read_text(encoding="utf-8"))
    manager = package_manager(package)
    failures = 0
    if manager == "npm":
        failures |= run("Install npm dependencies", ["npm", "ci"])
        failures |= run("npm dependency audit", ["npm", "audit", "--audit-level=high"])
        executable = ["npm", "run"]
    elif manager == "pnpm":
        failures |= run(
            "Install pnpm dependencies",
            ["corepack", "pnpm", "install", "--frozen-lockfile"],
        )
        failures |= run(
            "pnpm dependency audit",
            ["corepack", "pnpm", "audit", "--audit-level", "high"],
        )
        executable = ["corepack", "pnpm", "run"]
    else:
        lock = (ROOT / "yarn.lock").read_text(encoding="utf-8")[:200].lower()
        legacy = "yarn lockfile v1" in lock
        flag = "--frozen-lockfile" if legacy else "--immutable"
        failures |= run("Install Yarn dependencies", ["corepack", "yarn", "install", flag])
        audit = (
            ["corepack", "yarn", "audit", "--level", "high"]
            if legacy else ["corepack", "yarn", "npm", "audit", "--severity", "high"]
        )
        failures |= run("Yarn dependency audit", audit)
        executable = ["corepack", "yarn", "run"]

    scripts = package.get("scripts", {})
    if not isinstance(scripts, dict):
        print("package.json scripts must be an object.", file=sys.stderr)
        return 1
    if "typecheck" not in scripts and (ROOT / "tsconfig.json").is_file():
        tsc = ROOT / "node_modules" / ".bin" / "tsc"
        if tsc.is_file():
            failures |= run("TypeScript compiler", [str(tsc), "--noEmit"])
        else:
            print("tsconfig.json exists but TypeScript is not installed.", file=sys.stderr)
            failures |= 1
    eslint_config = any(
        (ROOT / name).is_file()
        for name in ("eslint.config.js", "eslint.config.mjs", "eslint.config.cjs")
    )
    if "lint" not in scripts and eslint_config:
        eslint = ROOT / "node_modules" / ".bin" / "eslint"
        if eslint.is_file():
            failures |= run("ESLint", [str(eslint), "."])
        else:
            print("ESLint config exists but ESLint is not installed.", file=sys.stderr)
            failures |= 1
    for name in ("lint", "typecheck", "test", "build"):
        if name in scripts:
            command = [*executable, name]
            if manager == "npm" and name == "test" and "vitest" in str(scripts[name]):
                command.extend(["--", "--run"])
            failures |= run(f"Frontend {name}", command)
        else:
            print(f"[SKIP] Frontend {name}: no package script declared")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
