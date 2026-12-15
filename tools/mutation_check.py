"""Hand-written mutation check: does the test suite notice when a security rule is removed?

Each mutant copies the project to a temp folder, breaks one rule, and runs the unit + API
tests. A mutant is "killed" when at least one test fails. A surviving mutant means a rule
has no test that really depends on it.

Run: python tools/mutation_check.py
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = "src/tenant_reports"

MUTANTS: list[tuple[str, str, str, str]] = [
    # (description, file, original text, broken text)
    (
        "tenant check skipped",
        "app.py",
        "if requested is not None and requested != user.tenant_id:",
        "if False:",
    ),
    (
        "reset does not sign out old sessions",
        "app.py",
        'db.execute("UPDATE sessions SET revoked = 1 WHERE user_id = ?", (user_id,))',
        "pass",
    ),
    (
        "reset code reusable",
        "app.py",
        "WHERE token_hash = ? AND used = 0 AND expires_at > ?",
        "WHERE token_hash = ? AND expires_at > ?",
    ),
    (
        "delete not scoped to tenant",
        "app.py",
        '"DELETE FROM users WHERE id = ? AND tenant_id = ?", (user_id, admin.tenant_id)',
        '"DELETE FROM users WHERE id = ? OR tenant_id = ?", (user_id, "")',
    ),
    (
        "lockout off by one",
        "app.py",
        'recent["n"] >= LOCKOUT_LIMIT',
        'recent["n"] > LOCKOUT_LIMIT',
    ),
    (
        "hidden field request allowed",
        "app.py",
        "forbidden = [f for f in requested if f not in allowed]",
        "forbidden = []",
    ),
    (
        "analyst sees cost",
        "policy.py",
        '"analyst": frozenset(ALL_FIELDS) - SENSITIVE_FIELDS,',
        '"analyst": frozenset(ALL_FIELDS) - {"margin", "customer_email"},',
    ),
    (
        "date span off by one",
        "reports.py",
        "if span_days(start, end) > MAX_SPAN_DAYS:",
        "if span_days(start, end) >= MAX_SPAN_DAYS:",
    ),
    (
        "CSV formula guard removed",
        "export.py",
        'return "\'" + value if value.startswith(FORMULA_TRIGGERS) else value',
        "return value",
    ),
    (
        "session never expires",
        "app.py",
        "WHERE s.token_hash = ? AND s.revoked = 0 AND s.expires_at > ?",
        "WHERE s.token_hash = ? AND s.revoked = 0 AND ? IS NOT NULL",
    ),
]


def run_mutant(description: str, file: str, original: str, broken: str) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "project"
        shutil.copytree(
            ROOT, work, ignore=shutil.ignore_patterns(".git", ".venv*", "__pycache__", ".*cache")
        )
        target = work / PKG / file
        source = target.read_text()
        if source.count(original) != 1:
            raise SystemExit(f"mutant '{description}': pattern not found exactly once in {file}")
        target.write_text(source.replace(original, broken))
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-x",
                "-p",
                "no:cacheprovider",
                "-m",
                "unit or api",
            ],
            cwd=work,
            capture_output=True,
            text=True,
            check=False,
        )
        caught_by = next(
            (
                line.split(" - ")[0]
                for line in result.stdout.splitlines()
                if line.startswith("FAILED")
            ),
            "",
        )
        if result.returncode != 0 and not caught_by:
            raise SystemExit(
                f"mutant '{description}' broke the run itself:\n{result.stdout[-2000:]}"
            )
        return result.returncode != 0, caught_by.removeprefix("FAILED ")


def main() -> int:
    survivors = []
    for mutant in MUTANTS:
        killed, caught_by = run_mutant(*mutant)
        print(f"{'killed  ' if killed else 'SURVIVED'}  {mutant[0]:<40} {caught_by}")
        if not killed:
            survivors.append(mutant[0])
    print(f"\n{len(MUTANTS) - len(survivors)}/{len(MUTANTS)} mutants killed")
    return 1 if survivors else 0


if __name__ == "__main__":
    raise SystemExit(main())
