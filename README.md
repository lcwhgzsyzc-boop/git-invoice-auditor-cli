# git-invoice-auditor-cli (Free)

**Git Commit & Time Log → Client Invoice Generator** — 100% local, zero
dependencies, Python 3 standard library only.

Turn your local Git history (or a generic commit / time-log CSV) into a
billable invoice with a per-commit audit trail, so you can answer "what did
you actually do this week?" in one click.

> **Need the Pro edition?** Multi-client rate cards, branded invoice
> Markdown/PDF, and a batch billing dashboard →
> [Get Git Invoice Auditor Pro](https://github.com/lcwhgzsyzc-boop/git-invoice-auditor-cli/releases).

## Why this exists

- Harvest / Toggl / FreshBooks charge **$9–$20 / user / month** and keep your
  data in the cloud.
- Open-source invoicing suites (Invoice Ninja, Kimai, Midday) are all
  **self-hosted web apps** — Docker, PHP, databases. Not "download and run".
- This tool is a **single file**. No account, no upload, no server.

## Features

- Scan a local repo with `--repo <path>` and filter by `--since` / `--until`
  / `--author` (extracts commit hash, timestamp, author, message, and
  insertions/deletions from `git log --numstat`).
- Or read a generic CSV with `--csv <path>` (commit CSV or time-log CSV).
- **Session Clustering**: consecutive commits within a configurable gap
  (`--session-gap 90`, in minutes) are merged into one coding session.
- **Auto-labelling**: each session is tagged Feature / Bugfix / Refactor /
  Docs / Ops from the commit messages.
- Billing: `--rate 85` (hourly) → hours → amount.

## Quick start

```bash
git clone https://github.com/lcwhgzsyzc-boop/git-invoice-auditor-cli

# Generate a realistic sample invoice (exit code 0)
python git_invoice.py --demo

# Invoice a real repository
python git_invoice.py --repo /path/to/repo --since 2026-11-01 --rate 85 \
  --client "Acme Corp" --out invoice_nov

# From a CSV
python git_invoice.py --csv commits.csv --rate 65
```

## Outputs

| File | Contents |
|---|---|
| `invoice_line_items.csv` | One row per billable session |
| `commit_evidence_log.csv` | One row per commit (the audit trail) |
| `invoice_summary.json` | Totals + machine-readable summary |

## CSV formats

Commit CSV header (minimum `timestamp,message`):

```csv
hash,timestamp,author,email,message,insertions,deletions,files
```

Time-log CSV header (measured hours; `hash` optional):

```csv
start,end,hours,description,client
```

## License

MIT — see [LICENSE](LICENSE).
