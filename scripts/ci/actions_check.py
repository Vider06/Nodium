from __future__ import annotations

import hashlib
import io
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERSION = "1.7.12"
SHA256 = "8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8"


def run(name: str, command: list[str]) -> int:
    print(f"\n## {name}\n$ {' '.join(command)}", flush=True)
    result = subprocess.run(command, cwd=ROOT, check=False)
    print(f"[{'PASS' if result.returncode == 0 else 'FAIL'}] {name}", flush=True)
    return result.returncode


def actionlint_binary() -> str:
    installed = shutil.which("actionlint")
    if installed:
        return installed
    binary = Path(tempfile.gettempdir()) / f"nodium-actionlint-{VERSION}"
    if binary.is_file():
        return str(binary)
    archive_name = f"actionlint_{VERSION}_linux_amd64.tar.gz"
    url = f"https://github.com/rhysd/actionlint/releases/download/v{VERSION}/{archive_name}"
    request = urllib.request.Request(url, headers={"User-Agent": "Nodium-CI"})
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = response.read()
    digest = hashlib.sha256(payload).hexdigest()
    if digest != SHA256:
        raise RuntimeError(f"actionlint checksum mismatch: expected {SHA256}, got {digest}")
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        member = archive.getmember("actionlint")
        if not member.isfile():
            raise RuntimeError("actionlint archive member is not a regular file")
        source = archive.extractfile(member)
        if source is None:
            raise RuntimeError("cannot extract actionlint binary")
        binary.write_bytes(source.read())
    binary.chmod(0o755)
    return str(binary)


def main() -> int:
    workflow_dir = ROOT / ".github" / "workflows"
    if not any([*workflow_dir.glob("*.yml"), *workflow_dir.glob("*.yaml")]):
        print("No GitHub Actions workflows found.")
        return 0
    failures = run(
        "actionlint",
        [actionlint_binary()],
    )
    zizmor = shutil.which("zizmor")
    if zizmor is None:
        print("[FAIL] zizmor executable not found; install zizmor before running this check.")
        return 1
    failures |= run(
        "zizmor security audit",
        [
            zizmor, "--min-severity=high", "--strict-collection",
            "--collect=workflows", ".github/workflows",
        ],
    )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
