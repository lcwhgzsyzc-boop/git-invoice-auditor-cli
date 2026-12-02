#!/usr/bin/env python3
"""Git Commit & Time Log -> Client Invoice (free edition, MIT).

100% local. Zero external dependencies (Python 3.8+ standard library only).

Reads a local Git repository (``git log --numstat``) or a generic commit /
time-log CSV, clusters commits into billable "coding sessions", tags each
session (Feature / Bugfix / Refactor / Docs / Ops), applies an hourly rate,
and emits an evidence-backed invoice bundle:

    invoice_line_items.csv    one row per billable session
    commit_evidence_log.csv   one row per commit (the audit trail)
    invoice_summary.json      totals + machine-readable summary

Example:
    python git_invoice.py --repo /path/to/repo --since 2026-11-01 --rate 85
    python git_invoice.py --demo
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from pathlib import Path

VERSION = "1.0.0"
DEFAULT_GAP_MINUTES = 90
MIN_SESSION_MINUTES = 15.0
MAX_SESSION_MINUTES = 480.0


@dataclass
class Commit:
    hash: str
    author: str
    email: str
    timestamp: datetime
    message: str
    insertions: int = 0
    deletions: int = 0
    files: int = 0

    def label(self) -> str:
        m = self.message.lower()
        if any(k in m for k in ("fix", "bug", "patch", "hotfix", "resolve", "regression")):
            return "Bugfix"
        if any(k in m for k in ("refactor", "clean", "rename", "tidy", "restructure", "simplify")):
            return "Refactor"
        if any(k in m for k in ("doc", "readme", "comment", "changelog", "license", "typo")):
            return "Docs"
        if any(k in m for k in ("ci", "deploy", "ops", "build", "release", "docker",
                                "config", "chore", "pipeline", "infra")):
            return "Ops"
        return "Feature"


@dataclass
class Session:
    session_id: str
    start: datetime
    end: datetime
    label: str
    commits: list  # list[Commit]
    minutes: float
    hours: float
    amount: float


# --------------------------------------------------------------------------- #
# Input: local Git repository
# --------------------------------------------------------------------------- #
def collect_commits_from_git(repo: str, since: str | None, until: str | None,
                             author: str | None) -> list[Commit]:
    cmd = ["git", "-C", repo, "log", "--numstat", "--date=iso-strict",
           "--pretty=format:%H%x09%an%x09%ae%x09%ad%x09%s"]
    if since:
        cmd.append(f"--since={since}")
    if until:
        cmd.append(f"--until={until}")
    if author:
        cmd.append(f"--author={author}")

    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace")
    if proc.returncode != 0:
        raise SystemExit(f"git log failed: {proc.stderr.strip() or 'unknown error'}")

    commits: list[Commit] = []
    current: Commit | None = None
    for line in proc.stdout.splitlines():
        if not line:
            continue
        fields = line.split("\t")
        if len(fields) >= 5:
            # commit header: hash \t author \t email \t iso-date \t subject
            try:
                ts = datetime.fromisoformat(fields[3])
            except ValueError:
                ts = datetime.now()
            current = Commit(hash=fields[0][:12], author=fields[1], email=fields[2],
                             timestamp=ts, message=fields[4])
            commits.append(current)
        elif current is not None and len(fields) >= 2 and fields[0] != "-":
            # numstat row: insertions \t deletions \t path
            try:
                current.insertions += int(fields[0])
                current.deletions += int(fields[1])
                current.files += 1
            except ValueError:
                pass
    commits.sort(key=lambda c: c.timestamp)
    return commits


# --------------------------------------------------------------------------- #
# Input: generic commit / time-log CSV
# --------------------------------------------------------------------------- #
def parse_csv(path: str) -> list[Commit]:
    p = Path(path)
    with p.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            raise SystemExit(f"CSV has no header: {path}")
        cols = {c.strip().lower() for c in reader.fieldnames}

        # Time-log shape: one row = one pre-measured work block.
        if {"hours"} & cols or ({"start", "end"} <= cols):
            commits: list[Commit] = []
            for i, row in enumerate(reader):
                ts = _parse_ts(row.get("start") or row.get("date") or row.get("timestamp"))
                hours = _to_float(row.get("hours"), 0.0)
                desc = (row.get("description") or row.get("task") or row.get("summary")
                        or f"time entry {i + 1}")
                commits.append(Commit(
                    hash=row.get("hash") or f"TIME-{i + 1:04d}",
                    author=row.get("author") or "unknown",
                    email=row.get("email") or "",
                    timestamp=ts,
                    message=desc,
                    insertions=int(_to_float(row.get("insertions"), 0.0)),
                    deletions=int(_to_float(row.get("deletions"), 0.0)),
                    files=int(_to_float(row.get("files"), 0.0)),
                ))
                # keep measured hours on the commit message queue via hidden attr
                commits[-1]._hours = hours  # type: ignore[attr-defined]
            commits.sort(key=lambda c: c.timestamp)
            return commits

        # Commit shape: one row = one commit.
        out: list[Commit] = []
        for i, row in enumerate(reader):
            ts = _parse_ts(row.get("timestamp") or row.get("date"))
            out.append(Commit(
                hash=row.get("hash") or f"CSV-{i + 1:04d}",
                author=row.get("author") or "unknown",
                email=row.get("email") or "",
                timestamp=ts,
                message=row.get("message") or row.get("summary") or "",
                insertions=int(_to_float(row.get("insertions"), 0.0)),
                deletions=int(_to_float(row.get("deletions"), 0.0)),
                files=int(_to_float(row.get("files"), 0.0)),
            ))
        out.sort(key=lambda c: c.timestamp)
        return out


def _parse_ts(value: str | None) -> datetime:
    if not value:
        return datetime.now()
    text = str(value).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M",
                "%Y-%m-%dT%H:%M", "%Y-%m-%d", "%m/%d/%Y %H:%M", "%d/%m/%Y %H:%M"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return datetime.now()


def _to_float(value: str | None, default: float = 0.0) -> float:
    if value is None:
        return default
    try:
        return float(str(value).replace(",", "").strip() or default)
    except ValueError:
        return default


# --------------------------------------------------------------------------- #
# Core: session clustering + billing
# --------------------------------------------------------------------------- #
def cluster_sessions(commits: list[Commit], gap_minutes: int,
                     rate: float) -> list[Session]:
    if not commits:
        return []
    sessions: list[Session] = []
    bucket: list[Commit] = [commits[0]]
    for c in commits[1:]:
        gap = (c.timestamp - bucket[-1].timestamp).total_seconds() / 60.0
        if gap <= gap_minutes:
            bucket.append(c)
        else:
            sessions.append(_make_session(bucket, rate, len(sessions) + 1))
            bucket = [c]
    sessions.append(_make_session(bucket, rate, len(sessions) + 1))
    return sessions


def _make_session(bucket: list[Commit], rate: float, idx: int) -> Session:
    start = min(c.timestamp for c in bucket)
    end = max(c.timestamp for c in bucket)
    # label = most frequent commit label in the bucket
    labels = [c.label() for c in bucket]
    label = max(set(labels), key=labels.count)

    measured = sum(getattr(c, "_hours", 0.0) for c in bucket)  # from time-log CSV
    if measured > 0:
        minutes = measured * 60.0
    else:
        span = (end - start).total_seconds() / 60.0
        minutes = max(MIN_SESSION_MINUTES, min(MAX_SESSION_MINUTES, span))

    hours = round(minutes / 60.0, 2)
    return Session(
        session_id=f"S{idx:03d}", start=start, end=end, label=label,
        commits=bucket, minutes=round(minutes, 1), hours=hours,
        amount=round(hours * rate, 2))


# --------------------------------------------------------------------------- #
# Demo data
# --------------------------------------------------------------------------- #
def generate_demo_commits() -> list[Commit]:
    base = datetime(2026, 11, 24, 9, 0, 0)
    specs = [
        ("a1b2c3d4e5f6", "feat: add client onboarding module", "Feature", 0, 62, 38, 4),
        ("b2c3d4e5f6a7", "feat: wire Stripe invoice webhook", "Feature", 14, 41, 12, 3),
        ("c3d4e5f6a7b8", "fix: race condition in invoice numbering", "Bugfix", 33, 8, 4, 1),
        ("d4e5f6a7b8c9", "refactor: extract tax calculator", "Refactor", 51, 30, 22, 2),
        ("e5f6a7b8c9d0", "docs: document billing API endpoints", "Docs", 68, 12, 4, 2),
        ("f6a7b8c9d0e1", "feat: retry failed webhook deliveries", "Feature", 96, 55, 20, 2),
        ("a7b8c9d0e1f2", "fix: timezone bug in weekly rollup", "Bugfix", 130, 6, 5, 1),
        ("b8c9d0e1f2a3", "chore: bump docker base image", "Ops", 160, 1, 1, 1),
        ("c9d0e1f2a3b4", "feat: export CSV statement for clients", "Feature", 190, 44, 18, 3),
        ("d0e1f2a3b4c5", "fix: sanitize commit messages in report", "Bugfix", 215, 3, 2, 1),
    ]
    commits: list[Commit] = []
    for hash_, msg, label, offset, ins, dele, files in specs:
        commits.append(Commit(
            hash=hash_, author="Alex Dev", email="alex@example.com",
            timestamp=base + timedelta(minutes=offset), message=msg,
            insertions=ins, deletions=dele, files=files))
    return commits


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #
def write_outputs(sessions: list[Session], commits: list[Commit],
                  rate: float, out_dir: Path, client: str, currency: str) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    line_items = out_dir / "invoice_line_items.csv"
    evidence = out_dir / "commit_evidence_log.csv"
    summary_path = out_dir / "invoice_summary.json"

    with line_items.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["session_id", "client", "start", "end", "label",
                    "commits", "hours", "rate", "amount", "currency"])
        for s in sessions:
            w.writerow([s.session_id, client, s.start.isoformat(), s.end.isoformat(),
                        s.label, len(s.commits), s.hours, rate, s.amount, currency])

    with evidence.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["hash", "timestamp", "author", "email", "message",
                    "insertions", "deletions", "files", "label"])
        for c in commits:
            w.writerow([c.hash, c.timestamp.isoformat(), c.author, c.email,
                        c.message, c.insertions, c.deletions, c.files, c.label()])

    total = round(sum(s.amount for s in sessions), 2)
    total_hours = round(sum(s.hours for s in sessions), 2)
    summary = {
        "generator": "git_invoice.py",
        "version": VERSION,
        "client": client,
        "currency": currency,
        "hourly_rate": rate,
        "sessions": len(sessions),
        "commits": len(commits),
        "total_hours": total_hours,
        "total_amount": total,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "line_items": [
            {
                "session_id": s.session_id,
                "start": s.start.isoformat(),
                "end": s.end.isoformat(),
                "label": s.label,
                "commits": [c.hash for c in s.commits],
                "minutes": s.minutes,
                "hours": s.hours,
                "amount": s.amount,
            }
            for s in sessions
        ],
    }
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                            encoding="utf-8")
    return summary


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Turn Git commits / time logs into an evidence-backed client invoice.")
    p.add_argument("--repo", help="Path to a local Git repository to scan.")
    p.add_argument("--csv", help="Path to a generic commit/time-log CSV.")
    p.add_argument("--since", help="Only commits after this date (YYYY-MM-DD).")
    p.add_argument("--until", help="Only commits before this date (YYYY-MM-DD).")
    p.add_argument("--author", help="Only commits by this author.")
    p.add_argument("--rate", type=float, default=85.0, help="Hourly rate (default 85).")
    p.add_argument("--session-gap", type=int, default=DEFAULT_GAP_MINUTES,
                   help="Minutes between commits that start a new session.")
    p.add_argument("--client", default="Acme Client", help="Client name for the invoice.")
    p.add_argument("--currency", default="USD", help="Invoice currency code.")
    p.add_argument("--out", default="demo_output", help="Output directory.")
    p.add_argument("--demo", action="store_true", help="Generate sample data and exit 0.")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.demo:
        commits = generate_demo_commits()
    elif args.repo:
        commits = collect_commits_from_git(args.repo, args.since, args.until, args.author)
    elif args.csv:
        commits = parse_csv(args.csv)
    else:
        print("Provide --repo, --csv, or --demo.", file=sys.stderr)
        return 2

    if not commits:
        print("[WARN] No commits found for the given filters; output is empty.")
    sessions = cluster_sessions(commits, args.session_gap, args.rate)
    summary = write_outputs(sessions, commits, args.rate,
                            Path(args.out), args.client, args.currency)

    print(f"OK: {len(commits)} commits -> {len(sessions)} sessions "
          f"-> {summary['total_hours']}h -> {summary['total_amount']} {args.currency}")
    print(f"Output written to: {Path(args.out).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
