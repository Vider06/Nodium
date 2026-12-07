from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

EXPECTED = (
    "detect",
    "repository-hygiene",
    "python-checks",
    "actions-check",
    "php-checks",
    "frontend-checks",
)


def main() -> int:
    try:
        results: dict[str, Any] = json.loads(os.environ.get("NEEDS", "{}"))
    except json.JSONDecodeError as exc:
        print(f"Invalid needs payload: {exc}", file=sys.stderr)
        return 2
    lines = [
        "## Nodium Verification Gate",
        "",
        "| Job | Result | Gate interpretation |",
        "|---|---|---|",
    ]
    failures: list[str] = []
    for job in EXPECTED:
        result = results.get(job)
        status = str(result.get("result", "unknown")) if isinstance(result, dict) else "missing"
        if status == "success":
            interpretation = "PASS"
        elif status == "skipped" and job in {"php-checks", "frontend-checks"}:
            interpretation = "SKIP — language not present yet"
        else:
            interpretation = f"FAIL — unexpected result: {status}"
            failures.append(job)
        lines.append(f"| {job} | **{status}** | {interpretation} |")
    lines.extend(["", f"### Final verdict: {'FAIL' if failures else 'PASS'}"])
    if failures:
        lines.extend(["", "Failed or missing jobs: " + ", ".join(failures)])
    report = "\n".join(lines) + "\n"
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        Path(summary).write_text(report, encoding="utf-8")
    print(report, flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
