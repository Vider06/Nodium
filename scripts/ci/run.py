from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
EXCLUDED_PARTS = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "vendor",
}
ACTIONLINT_VERSION = "1.7.12"
ACTIONLINT_SHA256 = "8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8"


class CIError(RuntimeError):
    """Raised when a required quality gate fails."""


class Runner:
    def __init__(self) -> None:
        self.results: list[tuple[str, str, str]] = []

    def record(self, name: str, status: str, detail: str = "") -> None:
        self.results.append((name, status, detail))
        marker = "PASS" if status == "passed" else "SKIP" if status == "skipped" else "FAIL"
        suffix = f" — {detail}" if detail else ""
        print(f"[{marker}] {name}{suffix}", flush=True)

    def command(
        self,
        name: str,
        command: list[str],
        *,
        cwd: Path = ROOT,
        optional: bool = False,
    ) -> bool:
        print(f"\n$ {' '.join(command)}", flush=True)
        try:
            result = subprocess.run(command, cwd=cwd, check=False)
        except FileNotFoundError as exc:
            if optional:
                self.record(name, "skipped", f"command not available: {command[0]}")
                return False
            raise CIError(f"Required command not found: {command[0]}") from exc
        if result.returncode != 0:
            raise CIError(f"{name} failed with exit code {result.returncode}")
        self.record(name, "passed")
        return True

    def summary(self) -> None:
        summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
        if not summary_path:
            return
        lines = ["## Nodium CI summary", "", "| Gate | Result | Details |", "|---|---|---|"]
        for name, status, detail in self.results:
            lines.append(f"| {name} | {status.upper()} | {detail or '—'} |")
        Path(summary_path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def repository_files(suffixes: set[str]) -> list[Path]:
    found: list[Path] = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or any(part in EXCLUDED_PARTS for part in path.parts):
            continue
        if path.suffix.lower() in suffixes:
            found.append(path)
    return sorted(found)


def detect_package_manager(manifest: dict[str, Any], directory: Path) -> str:
    declared = manifest.get("packageManager")
    if isinstance(declared, str):
        manager = declared.split("@", maxsplit=1)[0].lower()
        if manager in {"npm", "pnpm", "yarn"}:
            return manager
        raise CIError(f"Unsupported packageManager declaration: {declared}")

    lockfiles = {
        "npm": ("package-lock.json", "npm-shrinkwrap.json"),
        "pnpm": ("pnpm-lock.yaml",),
        "yarn": ("yarn.lock",),
    }
    detected = [
        manager
        for manager, names in lockfiles.items()
        if any((directory / name).is_file() for name in names)
    ]
    if len(detected) == 1:
        return detected[0]
    if not detected:
        raise CIError(
            f"No JavaScript lockfile in {directory}; commit a lockfile and declare "
            "packageManager in package.json."
        )
    raise CIError(
        f"Multiple JavaScript lockfiles in {directory}: {', '.join(detected)}. "
        "Declare exactly one packageManager in package.json."
    )


def actionlint_binary() -> str:
    installed = shutil.which("actionlint")
    if installed:
        return installed

    cache = Path(tempfile.gettempdir()) / f"nodium-actionlint-{ACTIONLINT_VERSION}"
    if cache.is_file():
        return str(cache)

    url = (
        "https://github.com/rhysd/actionlint/releases/download/"
        f"v{ACTIONLINT_VERSION}/actionlint_{ACTIONLINT_VERSION}_linux_amd64.tar.gz"
    )
    request = urllib.request.Request(url, headers={"User-Agent": "Nodium-CI"})
    with urllib.request.urlopen(request, timeout=60) as response:
        archive_bytes = response.read()

    digest = hashlib.sha256(archive_bytes).hexdigest()
    if digest != ACTIONLINT_SHA256:
        raise CIError(
            f"actionlint archive checksum mismatch: expected {ACTIONLINT_SHA256}, got {digest}"
        )

    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as archive:
        member = archive.getmember("actionlint")
        if not member.isfile():
            raise CIError("actionlint release archive does not contain a regular executable")
        source = archive.extractfile(member)
        if source is None:
            raise CIError("Could not read actionlint executable from release archive")
        cache.write_bytes(source.read())

    cache.chmod(0o755)
    return str(cache)


def check_configuration(runner: Runner) -> None:
    yaml_files = repository_files({".yml", ".yaml"})
    json_files = repository_files({".json"})

    for path in yaml_files:
        try:
            yaml.compose(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        except (yaml.YAMLError, UnicodeDecodeError) as exc:
            raise CIError(f"Invalid YAML in {path.relative_to(ROOT)}: {exc}") from exc
    runner.record("YAML syntax", "passed", f"{len(yaml_files)} files")

    for path in json_files:
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise CIError(f"Invalid JSON in {path.relative_to(ROOT)}: {exc}") from exc
    runner.record("JSON syntax", "passed", f"{len(json_files)} files")

    workflow_dir = ROOT / ".github" / "workflows"
    if workflow_dir.is_dir() and any(workflow_dir.glob("*.yml")) or (
        workflow_dir.is_dir() and any(workflow_dir.glob("*.yaml"))
    ):
        binary = actionlint_binary()
        runner.command("GitHub Actions workflow lint", [binary])
    else:
        runner.record("GitHub Actions workflow lint", "skipped", "no workflow files found")


def check_python(runner: Runner) -> None:
    python_files = repository_files({".py"})
    if not python_files:
        runner.record("Python checks", "skipped", "no Python files found")
        return

    runner.command(
        "Python bytecode compilation",
        [sys.executable, "-m", "compileall", "-q", "scripts/ci"],
    )
    runner.command(
        "Python lint",
        ["ruff", "check", *[str(p.relative_to(ROOT)) for p in python_files]],
    )
    runner.command("Python type checking", ["mypy", "--strict", "scripts/ci"])

    tests_dir = ROOT / "scripts" / "ci" / "tests"
    if tests_dir.is_dir() and any(tests_dir.glob("test_*.py")):
        runner.command("Python unit tests", ["pytest", "-q", "scripts/ci/tests"])
    else:
        runner.record("Python unit tests", "skipped", "no CI unit tests found")


def php_files() -> list[Path]:
    return [
        path
        for path in repository_files({".php"})
        if "vendor" not in path.parts
    ]


def check_php(runner: Runner) -> None:
    manifest = ROOT / "composer.json"
    files = php_files()
    if not manifest.is_file() and not files:
        runner.record("PHP checks", "skipped", "no Composer manifest or PHP source found")
        return

    if not shutil.which("php"):
        raise CIError("PHP source found but PHP is not installed on the runner")

    for path in files:
        runner.command(
            f"PHP syntax: {path.relative_to(ROOT)}",
            ["php", "-l", str(path.relative_to(ROOT))],
        )

    if not manifest.is_file():
        runner.record("Composer checks", "skipped", "composer.json not present")
        return
    if not shutil.which("composer"):
        raise CIError("composer.json found but Composer is not installed on the runner")

    runner.command("Composer manifest validation", ["composer", "validate", "--strict"])
    lockfile = ROOT / "composer.lock"
    if lockfile.is_file():
        runner.command(
            "Composer dependency installation",
            ["composer", "install", "--no-interaction", "--prefer-dist", "--no-progress"],
        )
        runner.command("Composer security audit", ["composer", "audit", "--locked"])
    else:
        raise CIError("composer.json exists without composer.lock; commit the lockfile")

    vendor_bin = ROOT / "vendor" / "bin"
    composer_data = json.loads(manifest.read_text(encoding="utf-8"))
    scripts = composer_data.get("scripts", {})
    if isinstance(scripts, dict) and "test" in scripts:
        runner.command(
            "Composer test script",
            ["composer", "run-script", "test", "--no-interaction"],
        )
    elif (vendor_bin / "phpunit").is_file():
        runner.command("PHPUnit tests", [str(vendor_bin / "phpunit")])
    elif any((ROOT / name).exists() for name in ("phpunit.xml", "phpunit.xml.dist")):
        raise CIError("PHPUnit configuration exists but vendor/bin/phpunit is missing")
    else:
        runner.record(
            "PHP tests",
            "skipped",
            "no PHPUnit binary or Composer test script configured",
        )

    phpstan_config = any(
        (ROOT / name).is_file() for name in ("phpstan.neon", "phpstan.neon.dist")
    )
    if phpstan_config and (vendor_bin / "phpstan").is_file():
        runner.command(
            "PHPStan static analysis",
            [str(vendor_bin / "phpstan"), "analyse", "--no-progress"],
        )
    elif phpstan_config:
        raise CIError("PHPStan configuration exists but vendor/bin/phpstan is missing")
    else:
        runner.record("PHPStan", "skipped", "no PHPStan configuration found")

    fixer_config = any(
        (ROOT / name).is_file() for name in (".php-cs-fixer.php", ".php-cs-fixer.dist.php")
    )
    if fixer_config and (vendor_bin / "php-cs-fixer").is_file():
        runner.command(
            "PHP-CS-Fixer",
            [str(vendor_bin / "php-cs-fixer"), "fix", "--dry-run", "--diff"],
        )
    elif fixer_config:
        raise CIError("PHP-CS-Fixer configuration exists but vendor/bin/php-cs-fixer is missing")

    if (ROOT / "pint.json").is_file() and (vendor_bin / "pint").is_file():
        runner.command("Laravel Pint", [str(vendor_bin / "pint"), "--test"])
    elif (ROOT / "pint.json").is_file():
        raise CIError("pint.json exists but vendor/bin/pint is missing")


def check_node(runner: Runner) -> None:
    manifest = ROOT / "package.json"
    if not manifest.is_file():
        runner.record("JavaScript/TypeScript checks", "skipped", "root package.json not present")
        return
    if not shutil.which("node") or not shutil.which("npm"):
        raise CIError("package.json found but Node.js/npm is not installed on the runner")

    package = json.loads(manifest.read_text(encoding="utf-8"))
    manager = detect_package_manager(package, ROOT)
    if manager == "npm":
        runner.command("Node dependency installation", ["npm", "ci"])
        runner.command("Node dependency audit", ["npm", "audit", "--audit-level=high"])
        executable = ["npm", "run"]
    elif manager == "pnpm":
        if not shutil.which("corepack"):
            raise CIError("pnpm project detected but corepack is not available")
        runner.command(
            "Node dependency installation",
            ["corepack", "pnpm", "install", "--frozen-lockfile"],
        )
        runner.command(
            "Node dependency audit",
            ["corepack", "pnpm", "audit", "--audit-level", "high"],
        )
        executable = ["corepack", "pnpm", "run"]
    else:
        if not shutil.which("corepack"):
            raise CIError("Yarn project detected but corepack is not available")
        version = str(package.get("packageManager", ""))
        yarn_lock = ROOT / "yarn.lock"
        legacy_lock = yarn_lock.is_file() and "yarn lockfile v1" in yarn_lock.read_text(
            encoding="utf-8"
        )[:200].lower()
        install_flag = (
            "--frozen-lockfile"
            if version.startswith("yarn@1.") or (not version and legacy_lock)
            else "--immutable"
        )
        runner.command(
            "Node dependency installation",
            ["corepack", "yarn", "install", install_flag],
        )
        audit_command = (
            ["corepack", "yarn", "audit", "--level", "high"]
            if install_flag == "--frozen-lockfile"
            else ["corepack", "yarn", "npm", "audit", "--severity", "high"]
        )
        runner.command("Node dependency audit", audit_command)
        executable = ["corepack", "yarn", "run"]

    scripts = package.get("scripts", {})
    if not isinstance(scripts, dict):
        raise CIError("package.json scripts field must be an object")

    completed_typecheck = False
    if "typecheck" not in scripts and (ROOT / "tsconfig.json").is_file():
        tsc = ROOT / "node_modules" / ".bin" / "tsc"
        if not tsc.is_file():
            raise CIError("tsconfig.json exists but TypeScript is not installed")
        runner.command("TypeScript compiler", [str(tsc), "--noEmit"])
        completed_typecheck = True

    if "lint" not in scripts and any(
        (ROOT / name).is_file()
        for name in ("eslint.config.js", "eslint.config.mjs", "eslint.config.cjs")
    ):
        eslint = ROOT / "node_modules" / ".bin" / "eslint"
        if not eslint.is_file():
            raise CIError("ESLint configuration exists but ESLint is not installed")
        runner.command("ESLint", [str(eslint), "."])

    for script in ("lint", "typecheck", "test", "build"):
        if script not in scripts:
            if script == "typecheck" and completed_typecheck:
                continue
            runner.record(f"Node {script}", "skipped", f"no '{script}' script in package.json")
            continue
        command = [*executable, script]
        if manager == "npm" and script == "test" and "vitest" in str(scripts[script]):
            command.append("--")
            command.append("--run")
        runner.command(f"Node {script}", command)


def main() -> int:
    runner = Runner()
    try:
        print("Nodium CI — repository-wide quality gates", flush=True)
        check_configuration(runner)
        check_python(runner)
        check_php(runner)
        check_node(runner)
        runner.record("Overall result", "passed")
        return 0
    except CIError as exc:
        runner.record("Overall result", "failed", str(exc))
        print(f"\nERROR: {exc}", file=sys.stderr, flush=True)
        return 1
    finally:
        runner.summary()


if __name__ == "__main__":
    raise SystemExit(main())
