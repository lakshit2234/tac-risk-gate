"""Publisher tests. Offline: every git repo here is a temp folder (a local bare repo stands in for GitHub)."""
import json
import shutil
import subprocess
from datetime import datetime, timezone

import pytest

from tacgate.data.recorder import append_rows
from tacgate.gate import export_site as ex
from tacgate.gate import live
from tacgate.gate import publish as pb
from tacgate.gate import spec as sp

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed; the publisher tests need a real git")

GRID = 300_000
SHA = sp.sha256_of()


def ms(text):
    return int(datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp() * 1000)


def run(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def world(tmp_path):
    """bare origin + a clone holding only README.md + a paper folder with 30 rows. Returns a namespace."""
    bare = tmp_path / "origin.git"
    run("init", "--bare", str(bare))
    run("symbolic-ref", "HEAD", "refs/heads/main", cwd=bare)
    seed = tmp_path / "work" / "tac-gate-live"
    seed.parent.mkdir()
    run("clone", str(bare), str(seed))
    run("config", "user.name", "tester", cwd=seed)
    run("config", "user.email", "t@example.invalid", cwd=seed)
    run("checkout", "-B", "main", cwd=seed)
    (seed / "README.md").write_text("data repo\n")
    run("add", "README.md", cwd=seed)
    run("commit", "-m", "readme", cwd=seed)
    run("push", "origin", "main", cwd=seed)

    clock_t = [ms("2026-12-12 12:00:30")]
    paper = tmp_path / "paper"
    live.init(paper, clock=lambda: ms("2026-12-12 10:02:30"), repo=tmp_path)
    s0 = live.read_start(paper)["paper_start_ms"]
    rows = [[live.utc_str(s0 + i * GRID), "0.003", i % 3, "-0.01", 0, "0.01", 0, "true", live.utc_str(s0 + i * GRID + 20_000), "20.000", SHA] for i in range(30)]
    append_rows(paper / "gate_states.csv", live.COLUMNS, rows)

    class W:
        pass
    w = W()
    w.bare, w.clone, w.paper, w.tmp, w.clock = bare, seed, paper, tmp_path, clock_t
    w.origin = str(seed.parent and run("remote", "get-url", "origin", cwd=seed))
    w.build = lambda d: ex.build_status(d, clock=lambda: clock_t[0])
    w.publish = lambda **kw: pb.publish_once(seed, expected_origin=w.origin, main_repo=tmp_path / "not-the-main-repo", paper_dir=paper, build=kw.get("build", w.build))
    return w


def count(w):
    return int(run("rev-list", "--count", "main", cwd=w.bare))


def test_expected_origin_constant_is_the_agreed_one():
    assert pb.EXPECTED_ORIGIN == "https://github.com/lakshit2234/tac-gate-live.git"


def test_refuses_wrong_origin(world):
    with pytest.raises(pb.PublishError, match="origin URL"):
        pb.publish_once(world.clone, expected_origin="https://github.com/someone/else.git", main_repo=world.tmp / "x", paper_dir=world.paper, build=world.build)
    assert count(world) == 1 and not (world.clone / "status.json").exists()


def test_default_origin_is_refused_for_a_local_remote(world):
    with pytest.raises(pb.PublishError, match="origin URL"):
        pb.check_repo(world.clone, main_repo=world.tmp / "x")


def test_refuses_not_a_git_repo(world):
    plain = world.tmp / "plain"
    plain.mkdir()
    with pytest.raises(pb.PublishError, match="not a git repo"):
        pb.check_repo(plain, expected_origin=world.origin, main_repo=world.tmp / "x")


def test_refuses_missing_folder(world):
    with pytest.raises(pb.PublishError, match="does not exist"):
        pb.check_repo(world.tmp / "nope", expected_origin=world.origin, main_repo=world.tmp / "x")


def test_refuses_extra_files(world):
    (world.clone / "notes.txt").write_text("x")
    with pytest.raises(pb.PublishError, match="notes.txt"):
        world.publish()
    assert count(world) == 1


def test_refuses_repo_dir_inside_main_repo(world):
    with pytest.raises(pb.PublishError, match="inside the main project repo"):
        pb.check_repo(world.clone, expected_origin=world.origin, main_repo=world.tmp / "work")


def test_first_publish_creates_snapshot_commit_and_second_amends(world):
    r1 = world.publish()
    assert "committed" in r1 and count(world) == 2
    assert run("log", "-1", "--format=%s", "main", cwd=world.bare).startswith("snapshot 20")
    world.clock[0] += 300_000
    world.paper.joinpath("gate_states.csv")  # same log; only generated_utc changes
    r2 = world.publish()
    assert "amended" in r2 and count(world) == 2
    world.clock[0] += 300_000
    world.publish()
    assert count(world) == 2
    assert run("log", "--format=%s", "main", cwd=world.bare).splitlines()[-1] == "readme"


def test_pushed_file_equals_exporter_output_with_only_whitelisted_keys(world):
    world.publish()
    pushed = run("show", "main:status.json", cwd=world.bare)
    expected = world.build(world.paper)
    assert json.loads(pushed) == json.loads(json.dumps(expected))
    assert set(json.loads(pushed)) == set(ex.TOP_KEYS)
    assert run("ls-tree", "--name-only", "main", cwd=world.bare).split() == ["README.md", "status.json"]


def test_exporter_refusal_means_no_push(world):
    world.publish()
    before = run("rev-parse", "main", cwd=world.bare)
    # corrupt the spec hash of a row: the exporter must refuse
    log = world.paper / "gate_states.csv"
    log.write_text(log.read_text().replace(SHA, "0" * 64, 1))
    with pytest.raises(pb.PublishError, match="exporter refused"):
        world.publish()
    assert run("rev-parse", "main", cwd=world.bare) == before


def test_exporter_refusal_when_paper_files_are_missing(world):
    with pytest.raises(pb.PublishError, match="exporter refused"):
        pb.publish_once(world.clone, expected_origin=world.origin, main_repo=world.tmp / "x", paper_dir=world.tmp / "empty", build=world.build)
    assert count(world) == 1


def test_next_run_is_the_5_minute_boundary_plus_60_seconds():
    assert pb.next_run_ms(ms("2026-12-12 12:00:00")) == ms("2026-12-12 12:01:00")
    assert pb.next_run_ms(ms("2026-12-12 12:00:59")) == ms("2026-12-12 12:01:00")
    assert pb.next_run_ms(ms("2026-12-12 12:01:00")) == ms("2026-12-12 12:06:00")
    assert pb.next_run_ms(ms("2026-12-12 12:04:59")) == ms("2026-12-12 12:06:00")
    assert pb.next_run_ms(ms("2026-12-12 12:59:30")) == ms("2026-12-12 13:01:00")


def test_loop_stops_after_ten_consecutive_failures(world):
    calls = []

    def bad(_):
        calls.append(1)
        raise ex.ExportError("boom")
    code = pb.run_loop(world.clone, expected_origin=world.origin, main_repo=world.tmp / "x", paper_dir=world.paper, build=bad,
                       clock=lambda: world.clock[0], sleep=lambda s: None)
    assert code == 1 and len(calls) == 10 and count(world) == 1


def test_loop_resets_the_failure_count_on_success(world):
    seq = iter([True] * 9 + [False] + [True] * 9 + [False])  # never 10 in a row; stopped by max_cycles
    def flaky(d):
        if next(seq):
            raise ex.ExportError("boom")
        return world.build(d)
    code = pb.run_loop(world.clone, expected_origin=world.origin, main_repo=world.tmp / "x", paper_dir=world.paper, build=flaky,
                       clock=lambda: world.clock[0], sleep=lambda s: None, max_cycles=20)
    assert code == 0


def test_loop_ctrl_c_exits_cleanly(world):
    def interrupt(_):
        raise KeyboardInterrupt
    assert pb.run_loop(world.clone, expected_origin=world.origin, main_repo=world.tmp / "x", paper_dir=world.paper, build=world.build,
                       clock=lambda: world.clock[0], sleep=interrupt) == 0


def test_loop_refuses_a_bad_setup_before_sleeping(world):
    slept = []
    with pytest.raises(pb.PublishError):
        pb.run_loop(world.clone, expected_origin="https://example.invalid/x.git", main_repo=world.tmp / "x", sleep=slept.append)
    assert not slept


def test_cli_has_no_origin_flag_and_refuses_a_wrong_origin(world, capsys):
    import inspect
    assert "origin" not in inspect.getsource(pb.main).split("add_argument", 1)[1].split("args = ")[0].lower()
    assert pb.main(["--repo-dir", str(world.clone), "--once"]) == 1  # real constant != the local bare path
    assert "origin URL" in capsys.readouterr().err


def test_no_secrets_or_shell_strings_in_the_publisher():
    src = pb.__file__
    text = open(src, encoding="utf-8").read()
    assert "shell=True" not in text and "token" not in text.lower().replace("no tokens", "") and "password" not in text.lower()
