from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVENT = os.environ.get("EVENT", "")
MAX_FILE_MB = int(os.environ.get("MAX_FILE_MB", "5"))
SECRET_PATH = re.compile(
    r"(^|/)\.env(\.[^/]+)?$|\.(pem|key|p12|pfx|jks|keystore)$|"
    r"(^|/)id_(rsa|dsa|ecdsa|ed25519)$",
    re.IGNORECASE,
)
SAFE_SECRET_PATH = re.compile(
    r"\.(example|sample|template|dist)$|(^|/)config/config\.example\.env$|\.example\.env$",
    re.IGNORECASE,
)


class Hygiene:
    def __init__(self) -> None:
        self.errors = 0
        self.warnings = 0

    def report(self, level: str, message: str, path: str = "", line: int = 0) -> None:
        if level == "error":
            self.errors += 1
        else:
            self.warnings += 1
        fields = []
        if path:
            fields.append(f"file={path.replace('%', '%25').replace(',', '%2C')}")
        if line:
            fields.append(f"line={line}")
        escaped = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::{level} {','.join(fields)}::{escaped}")

    def git(self, *args: str, check: bool = True) -> str:
        result = subprocess.run(
            ("git", *args), cwd=ROOT, check=check, capture_output=True,
            text=True, errors="replace",
        )
        return result.stdout

    def tracked_files(self) -> list[str]:
        return [item for item in self.git("ls-files", "-z").split("\0") if item]

    def check_paths(self, files: list[str]) -> None:
        for path in files:
            if SECRET_PATH.search(path) and not SAFE_SECRET_PATH.search(path):
                self.report(
                    "error",
                    "tracked path looks like a private key or environment secret; remove it and rotate any exposed credential",
                    path, 1,
                )
        lowered: dict[str, list[str]] = {}
        for path in files:
            lowered.setdefault(path.casefold(), []).append(path)
        for collisions in lowered.values():
            if len(collisions) > 1:
                self.report(
                    "error",
                    "tracked paths collide on case-insensitive filesystems: " + ", ".join(collisions),
                )
        max_bytes = MAX_FILE_MB * 1024 * 1024
        for path in files:
            if path.endswith(("Cargo.lock", "package-lock.json")):
                continue
            try:
                size = (ROOT / path).stat().st_size
            except OSError:
                continue
            if size > max_bytes:
                self.report(
                    "warning",
                    f"tracked file is {size / (1024 * 1024):.1f} MiB (soft limit {MAX_FILE_MB} MiB)",
                    path, 1,
                )

    def check_conflicts(self) -> None:
        output = self.git(
            "grep", "-nIE", r"^(<<<<<<<|=======|>>>>>>>)($| )",
            "--", ".", ":!*.md", check=False,
        )
        for item in output.splitlines():
            match = re.match(r"(.+?):(\d+):", item)
            if match:
                self.report("error", "possible unresolved merge-conflict marker", match.group(1), int(match.group(2)))

    def check_line_endings(self, files: list[str]) -> None:
        critical = re.compile(r"\.(sh|ya?ml|env|toml)$|(^|/)Dockerfile[^/]*$|(^|/)Makefile$")
        for path in files:
            if not critical.search(path):
                continue
            try:
                content = (ROOT / path).read_bytes()
            except OSError:
                continue
            if b"\r\n" in content:
                self.report("error", "CRLF line endings are not allowed in this source/configuration file", path, 1)

    def check_structured_files(self, files: list[str]) -> None:
        import tomllib
        import yaml

        for relative in files:
            path = ROOT / relative
            suffix = path.suffix.lower()
            if suffix not in {".json", ".yaml", ".yml", ".toml"}:
                continue
            try:
                content = path.read_text(encoding="utf-8")
                if suffix == ".json":
                    if re.search(r"(^|/)(tsconfig|jsconfig)[^/]*\.json$", relative):
                        continue
                    json.loads(content)
                elif suffix in {".yaml", ".yml"}:
                    list(yaml.safe_load_all(content))
                else:
                    tomllib.loads(content)
            except (OSError, UnicodeError, json.JSONDecodeError, ValueError, yaml.YAMLError) as exc:
                line = getattr(exc, "lineno", 1)
                self.report(
                    "error",
                    f"invalid {suffix.lstrip('.').upper()} syntax: {str(exc).splitlines()[0]}",
                    relative, line,
                )

    def check_whitespace(self) -> None:
        if EVENT == "pull_request":
            diff = self.git("diff", "--check", "HEAD^1", "HEAD", "--", ".", ":!*.md", check=False)
        elif EVENT == "push" and subprocess.run(
            ("git", "rev-parse", "-q", "--verify", "HEAD^"),
            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
        ).returncode == 0:
            diff = self.git("diff", "--check", "HEAD^", "HEAD", "--", ".", ":!*.md", check=False)
        else:
            diff = ""
        for item in diff.splitlines():
            match = re.match(r"(.+?):(\d+):\s*(.*)", item)
            if match:
                self.report("warning", match.group(3), match.group(1), int(match.group(2)))

    def run(self) -> int:
        files = self.tracked_files()
        print(f"Inspecting {len(files)} tracked files")
        self.check_paths(files)
        self.check_conflicts()
        self.check_line_endings(files)
        self.check_structured_files(files)
        self.check_whitespace()
        print(f"Repository hygiene: {self.errors} error(s), {self.warnings} warning(s)")
        return 1 if self.errors else 0


if __name__ == "__main__":
    raise SystemExit(Hygiene().run())
