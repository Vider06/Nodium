from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PATTERNS = (
    ("GitHub token", re.compile(r"\bgh[pousr]_" + r"[A-Za-z0-9_]{20,}\b")),
    ("GitHub fine-grained token", re.compile(r"\bgithub" + r"_pat_[A-Za-z0-9_]{20,}\b")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Private key header", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----")),
    ("Slack token", re.compile(r"\bxox[baprs]" + r"-[A-Za-z0-9-]{10,}\b")),
    ("Stripe live secret", re.compile(r"\bsk_live" + r"_[0-9A-Za-z]{24,}\b")),
)


def main() -> int:
    result = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True,
    )
    findings = 0
    for relative in (item for item in result.stdout.decode().split("\0") if item):
        path = ROOT / relative
        try:
            if path.stat().st_size > 5 * 1024 * 1024:
                continue
            raw = path.read_bytes()
        except OSError:
            continue
        if b"\0" in raw:
            continue
        for line_number, line in enumerate(raw.decode("utf-8", errors="replace").splitlines(), 1):
            for name, pattern in PATTERNS:
                match = pattern.search(line)
                if match:
                    value = match.group()
                    redacted = f"{value[:4]}…{value[-4:]} ({len(value)} chars)"
                    print(
                        f"::error file={relative},line={line_number},title={name}::"
                        f"{name} pattern matched {redacted}; rotate it if genuine."
                    )
                    findings += 1
    print(f"Secret pattern scan: {findings} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
