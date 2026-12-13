# Live publishing

Prototype under paper validation. This only moves a status snapshot to a web page. It claims nothing about the gate.

## Why this design

Netlify's free plan allows only about 20 production deploys a month, so the page is deployed once and its **data** travels separately:

```
paper runner (laptop) -> gate_states.csv
publisher (laptop, every 5 min) -> status.json -> public repo lakshit2234/tac-gate-live (branch main)
page (browser, every 60 s) -> https://raw.githubusercontent.com/lakshit2234/tac-gate-live/main/status.json
```

The publisher runs the same exporter as the dashboard (`export_site.build_status`), so the same whitelist and the same spec-hash and row checks apply. If the exporter refuses, nothing is pushed.

## One-time setup

1. Create the clone **outside** the main project folder:

```powershell
git clone https://github.com/lakshit2234/tac-gate-live.git "D:\TAC GATE\tac-gate-live"
```

2. Make sure `git push` to that repo already works from your machine (Git Credential Manager sign-in). The publisher uses your existing git credentials. **No token or secret is stored in the code, the logs or these docs**, and it never asks for a password (`GIT_TERMINAL_PROMPT=0`).
3. Deploy the `site` folder once (see `docs/web_dashboard.md`).

## Commands (Windows PowerShell)

One snapshot:

```powershell
cd "D:\TAC GATE\tac-risk-gate"
python -m tacgate.gate.publish --repo-dir "D:\TAC GATE\tac-gate-live" --once
```

Loop (every 5-minute boundary plus 60 s; the paper runner should be running too):

```powershell
python -m tacgate.gate.publish --repo-dir "D:\TAC GATE\tac-gate-live"
```

Each line starts with a UTC time, for example `2026-12-13 09:06:01 published (amended): 24 rows, last decision 2026-12-13 09:05:00`.

## Guards (all tested)

The publisher refuses to run if: the folder is not a git repo; `origin` is not exactly `https://github.com/lakshit2234/tac-gate-live.git` (a constant in the code, deliberately not a command-line flag); the folder is inside the main project repo; the folder holds anything other than `README.md`, `status.json` and `.git`; or the branch is not `main`. It uses fixed git argument lists, never a shell string.

## History stays small

The first publish makes a commit `snapshot <UTC time>`. Later publishes `git commit --amend` that commit and push with `--force-with-lease`, so the repo keeps two commits (README and one snapshot) instead of growing every 5 minutes.

## Latency

Publisher runs about every 5 minutes; GitHub caches raw files for roughly 5 minutes; the page polls every minute. Expect the data to be about 5 to 10 minutes behind. The page says so.

## When the laptop is off or asleep

Nothing is published, so the last snapshot stays online. The page shows two warnings: "snapshot older than 60 minutes" (from `generated_utc`) and "The paper runner has not logged for X minutes. The laptop may be off or asleep." (from `last_decision_time_utc`, after 15 minutes). If a refresh fails, the page keeps the last good data and shows "Update failed at <time>; showing data from <generated_utc>".

## Privacy

The data repo is **public**. It contains only the whitelisted fields: states, cut-offs, shares, paper dates, hourly state timeline and the spec hash. No raw klines, recorder data, holdout data, keys or paths. The page treats the remote file as untrusted: it validates shape, finite numbers, states 0/1/2 and string lengths, ignores unknown keys, and draws only with `textContent`.

## Failure modes

- Exporter refuses (hash mismatch, missing files): reason printed, no push; fix the cause. It retries next cycle.
- Network or git failure: logged, retried next cycle. After 10 failures in a row the loop exits with a non-zero code.
- Push rejected by `--force-with-lease` (someone else changed the repo): it fails and retries; check the clone with `git status` and `git fetch`.
- Page cannot fetch the remote file: it falls back once to the `data/status.json` deployed with the page, otherwise shows "no data" with a short reason.

## How to stop

Press Ctrl+C in the window (clean exit), or close the window. The runner is separate and unaffected.
