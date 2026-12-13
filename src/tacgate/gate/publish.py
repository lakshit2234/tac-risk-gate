"""Publish the dashboard status file to the small public data repo, every 5 minutes.

Read-only with respect to the paper log. It builds the whitelisted status with the exporter (same hash and row
checks), writes status.json into a local clone of the public data repo and pushes it. No tokens: git uses the
credentials the user already has. The data repo keeps two commits: README and one "snapshot" commit that is amended.

    python -m tacgate.gate.publish --repo-dir "D:\\TAC GATE\\tac-gate-live" [--once] [--interval-seconds 300]
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import subprocess
import sys
import time
from pathlib import Path

from tacgate.data import binance_klines as bk
from tacgate.data import recorder
from tacgate.gate import export_site as ex
from tacgate.gate import live

EXPECTED_ORIGIN = "https://github.com/lakshit2234/tac-gate-live.git"
BRANCH = "main"
ALLOWED_NAMES = {"README.md", "status.json", ".git"}
OFFSET_MS = 60_000  # run one minute after each 5-minute boundary
MAX_CONSECUTIVE_FAILURES = 10
SNAPSHOT_PREFIX = "snapshot"
GIT_TIMEOUT_S = 120


class PublishError(RuntimeError):
    """A guard refused, or a step failed. The message is the reason, printed as one line."""


def stamp(ms: int | None = None) -> str:
    return live.utc_str(bk.now_ms() if ms is None else ms)


def log(msg: str, ms: int | None = None, err: bool = False) -> None:
    print(f"{stamp(ms)} {msg}", file=sys.stderr if err else sys.stdout, flush=True)


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    """Run git with a fixed argument list (never a shell string). Never prompts for credentials."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env, timeout=GIT_TIMEOUT_S)
    except FileNotFoundError as exc:
        raise PublishError("git is not installed or not on PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise PublishError(f"git {args[0]} timed out after {GIT_TIMEOUT_S} s") from exc
    if check and r.returncode != 0:
        detail = (r.stderr or r.stdout).strip().replace("\n", " | ")[:300]
        raise PublishError(f"git {args[0]} failed: {detail}")
    return r


def _is_inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def check_repo(repo_dir: Path, expected_origin: str = EXPECTED_ORIGIN, main_repo: Path = live.REPO) -> Path:
    """All guards. Returns the resolved folder or raises PublishError."""
    repo_dir = Path(repo_dir)
    if not repo_dir.is_dir():
        raise PublishError(f"repo dir does not exist: {repo_dir}")
    repo_dir = repo_dir.resolve()
    if _is_inside(repo_dir, main_repo):
        raise PublishError("repo dir is inside the main project repo; use a separate clone outside it")
    if not (repo_dir / ".git").exists():
        raise PublishError("repo dir is not a git repo (no .git)")
    top = git(repo_dir, "rev-parse", "--show-toplevel", check=False)
    if top.returncode != 0 or Path(top.stdout.strip()).resolve() != repo_dir:
        raise PublishError("repo dir is not the top folder of a git repo")
    origin = git(repo_dir, "remote", "get-url", "origin", check=False)
    if origin.returncode != 0 or origin.stdout.strip() != expected_origin:
        raise PublishError(f"origin URL is not exactly {expected_origin}")
    extra = sorted(p.name for p in repo_dir.iterdir() if p.name not in ALLOWED_NAMES)
    if extra:
        raise PublishError("repo dir holds files other than README.md and status.json: " + ", ".join(extra[:5]))
    branch = git(repo_dir, "symbolic-ref", "--short", "HEAD", check=False).stdout.strip()
    if branch != BRANCH:
        raise PublishError(f"repo dir is on branch '{branch}', not '{BRANCH}'")
    return repo_dir


def publish_once(repo_dir: Path, expected_origin: str = EXPECTED_ORIGIN, main_repo: Path = live.REPO,
                 paper_dir: Path = live.PAPER_DIR, build=None) -> str:
    """One cycle. Returns a one-line result. Raises PublishError on any refusal or failure (nothing pushed then)."""
    repo_dir = check_repo(repo_dir, expected_origin, main_repo)
    build = build or ex.build_status
    try:
        data = build(paper_dir)
    except ex.ExportError as exc:
        raise PublishError(f"exporter refused: {exc}") from exc
    ex.write_atomic(data, repo_dir / "status.json")
    git(repo_dir, "add", "status.json")
    if git(repo_dir, "diff", "--cached", "--quiet", check=False).returncode == 0 and git(repo_dir, "rev-parse", "--verify", "HEAD", check=False).returncode == 0:
        # file identical to HEAD (only possible if generated_utc did not change); nothing to push
        return "no change, nothing pushed"
    head = git(repo_dir, "log", "-1", "--format=%s", check=False)
    msg = f"{SNAPSHOT_PREFIX} {stamp()}"
    if head.returncode == 0 and head.stdout.strip().startswith(SNAPSHOT_PREFIX):
        git(repo_dir, "commit", "--amend", "-m", msg)
        how = "amended"
    else:
        git(repo_dir, "commit", "-m", msg)
        how = "committed"
    git(repo_dir, "push", "--force-with-lease", "origin", BRANCH)
    return f"published ({how}): {data['rows_logged']} rows, last decision {data['last_decision_time_utc']}"


def next_run_ms(now_ms: int, interval_s: int = 300) -> int:
    """Next 5-minute boundary plus 60 s, strictly after now."""
    return recorder.next_target_ms(now_ms, interval_s, OFFSET_MS)


def run_loop(repo_dir: Path, interval_s: int = 300, expected_origin: str = EXPECTED_ORIGIN, main_repo: Path = live.REPO,
             paper_dir: Path = live.PAPER_DIR, build=None, clock=bk.now_ms, sleep=time.sleep,
             max_failures: int = MAX_CONSECUTIVE_FAILURES, max_cycles: int | None = None) -> int:
    check_repo(repo_dir, expected_origin, main_repo)  # a bad setup stops at once
    fails = cycles = 0
    try:
        while True:
            now = clock()
            wait = (next_run_ms(now, interval_s) - now) / 1000
            log(f"next run at {stamp(next_run_ms(now, interval_s))}")
            sleep(wait)
            try:
                log(publish_once(repo_dir, expected_origin, main_repo, paper_dir, build))
                fails = 0
            except PublishError as exc:
                fails += 1
                log(f"FAILED ({fails} in a row, will retry next cycle): {exc}", err=True)
                if fails >= max_failures:
                    log(f"stopping after {fails} consecutive failures", err=True)
                    return 1
            cycles += 1
            if max_cycles is not None and cycles >= max_cycles:
                return 0
    except KeyboardInterrupt:
        log("stopped by user")
        return 0


def main(argv: list[str] | None = None, expected_origin: str = EXPECTED_ORIGIN) -> int:
    ap = argparse.ArgumentParser(description="Publish status.json to the public data repo (no tokens; uses your existing git credentials).")
    ap.add_argument("--repo-dir", required=True, help="local clone of the data repo, outside the main repo")
    ap.add_argument("--once", action="store_true", help="publish one snapshot and exit")
    ap.add_argument("--interval-seconds", type=int, default=300)
    args = ap.parse_args(argv)
    repo_dir = Path(args.repo_dir)
    try:
        if args.once:
            log(publish_once(repo_dir, expected_origin))
            return 0
        return run_loop(repo_dir, args.interval_seconds, expected_origin)
    except PublishError as exc:
        log(f"REFUSED: {exc}", err=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
