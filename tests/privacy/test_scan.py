"""Repository privacy scanner (ajs/privacy/scan.py).

Fake secrets and personal data are assembled at runtime (string concatenation), so
this file itself passes the scanner. Denylist words are fictional.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from ajs.privacy import scan

# --------------------------------------------------------------------------- fixtures (fake values)

FAKE_SECRETS = {
    "aws-access-key": "key = AKIA" + "Q" * 16,
    "github-token": "token ghp_" + "a1" * 18,
    "anthropic-key": "sk-" + "ant-" + "x" * 24,
    "openai-key": "sk-" + "proj-" + "A1" * 20,
    "google-api-key": "AIza" + "B" * 35,
    "slack-token": "xox" + "b-" + "1234567890-abcdef",
    "private-key": "-----BEGIN " + "OPENSSH PRIVATE KEY-----",
    "jwt": "eyJ" + "a" * 12 + ".eyJ" + "b" * 12 + "." + "c" * 12,
    "hardcoded-password": "password = " + '"' + "hunter" + "22" + '"',
}
BLOCKED_EMAIL = "jane.doe" + "@" + "corp-mail.io"
PRIVATE_HOME = "/home/" + "jdoe" + "/notes/offer.txt"
PHONE = "+4" + "8 601 234 567"


def _rules(findings, *, blocking=None):
    return {f.rule for f in findings if blocking is None or f.blocking is blocking}


@pytest.fixture
def no_denylist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty denylist and an isolated git configuration (no user hooks, no global identity)."""
    empty = tmp_path / "empty-denylist.txt"
    empty.write_text("", encoding="utf-8")
    monkeypatch.delenv("AJS_PRIVACY_DENYLIST", raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Alex Example")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "alex@example.com")
    return empty


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path, no_denylist: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "proj"
    path.mkdir()
    _git(path, "init", "-q")
    monkeypatch.chdir(path)
    return path


# --------------------------------------------------------------------------- text rules


@pytest.mark.parametrize("rule,text", sorted(FAKE_SECRETS.items()))
def test_secret_patterns(rule: str, text: str) -> None:
    findings = scan.scan_text("f.txt", "line one\n" + text + "\n", scan.Denylist([], [], []))
    hits = [f for f in findings if f.category == "secret"]
    assert rule in {f.rule for f in hits}
    assert all(f.blocking and f.line == 2 for f in hits)


def test_clean_text_passes() -> None:
    text = (
        "Alex Example <alex@example.com>, +00 000 000 000, /home/user/project, /Users/alex/cv\n"
        "git clone git@github.com:example/agentic-job-search.git\n"
        "Contact: 12345+alex@users.noreply.github.com or team@jobs.example.org\n"
    )
    assert scan.scan_text("README.md", text, scan.Denylist([], [], [])) == []


def test_personal_data_rules() -> None:
    deny = scan.Denylist([], [], [])
    assert _rules(scan.scan_text("a", "mail " + BLOCKED_EMAIL, deny), blocking=True) == {"email-address"}
    assert _rules(scan.scan_text("a", "see " + PRIVATE_HOME, deny), blocking=True) == {"absolute-home-path"}
    assert _rules(scan.scan_text("a", "C:\\Users\\" + "jdoe" + "\\cv.pdf", deny)) == {"absolute-home-path"}
    assert _rules(scan.scan_text("a", "call " + PHONE, deny), blocking=False) == {"phone-number"}


def test_denylist_block_warn_allow(tmp_path: Path) -> None:
    path = tmp_path / "denylist.txt"
    path.write_text(
        "# private words\n!zebracorn-blocked\n?quuxville\n=https://zebracorn-blocked.example.org\n", encoding="utf-8"
    )
    deny = scan.Denylist.load(path)
    assert (len(deny.block), len(deny.warn), len(deny.allow)) == (1, 1, 1)
    blocked = scan.scan_text("a", "Meeting with the Zebracorn-Blocked team", deny)
    assert [(f.category, f.blocking) for f in blocked] == [("denylist", True)]
    warned = scan.scan_text("a", "Lives in Quuxville.", deny)
    assert [(f.rule, f.blocking) for f in warned] == [("warn-entry-1", False)]
    assert scan.scan_text("a", "quuxvilleous is another word", deny) == []
    assert scan.scan_text("a", "docs: https://zebracorn-blocked.example.org/guide", deny) == []


def test_missing_denylist_is_empty(tmp_path: Path) -> None:
    deny = scan.Denylist.load(tmp_path / "absent.txt")
    assert (deny.block, deny.warn, deny.allow) == ([], [], [])


def test_denylist_resolution_order(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _git(repo, "config", "ajs.denylist", str(tmp_path / "from-git.txt"))
    assert scan.resolve_denylist(None, repo) == tmp_path / "from-git.txt"
    monkeypatch.setenv("AJS_PRIVACY_DENYLIST", str(tmp_path / "from-env.txt"))
    assert scan.resolve_denylist(None, repo) == tmp_path / "from-env.txt"
    assert scan.resolve_denylist(str(tmp_path / "cli.txt"), repo) == tmp_path / "cli.txt"


# --------------------------------------------------------------------------- file names and blobs


@pytest.mark.parametrize(
    "name,rule",
    [
        ("state/ajs.db", "database-file"),
        ("x.sqlite3-wal", "database-file"),
        (".env", "env-file"),
        ("config/.env.local", "env-file"),
        ("keys/id_rsa", "key-file"),
        ("server.pem", "key-file"),
        ("data-home/browser-profile/Default/Preferences", "browser-profile"),
        ("exports/cookies.txt", "cookies"),
        ("logs/session.jsonl", "session-log"),
        (".claude/settings.local.json", "local-claude-settings"),
        ("CLAUDE.local.md", "local-claude-settings"),
    ],
)
def test_forbidden_file_names(name: str, rule: str) -> None:
    assert rule in _rules(scan.scan_name(name), blocking=True)


@pytest.mark.parametrize("name", ["ajs/db.py", "templates/cv/cv.html.j2", "docs/privacy.md", ".claude/settings.json"])
def test_allowed_file_names(name: str) -> None:
    assert scan.scan_name(name) == []


def test_binary_blob_checks_secrets_only() -> None:
    secret = FAKE_SECRETS["aws-access-key"].encode()
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8 + b"tEXt" + secret + b" " + BLOCKED_EMAIL.encode()
    findings = scan.scan_blob("docs/screenshot.png", png, scan.Denylist([], [], []))
    assert [(f.category, f.rule, f.line) for f in findings] == [("secret", "aws-access-key", 0)]


def test_lock_file_and_large_files_skip_content() -> None:
    deny = scan.Denylist([], [], [])
    assert scan.scan_blob("uv.lock", FAKE_SECRETS["github-token"].encode(), deny) == []
    big = (FAKE_SECRETS["github-token"] + "\n").encode() * (scan.MAX_BYTES // 40 + 10)
    assert len(big) > scan.MAX_BYTES and scan.scan_blob("big.txt", big, deny) == []


# --------------------------------------------------------------------------- command line modes


def test_path_mode_outside_git(tmp_path: Path, no_denylist: Path, monkeypatch, capsys) -> None:
    tree = tmp_path / "tree"
    (tree / "docs").mkdir(parents=True)
    (tree / "docs" / "ok.md").write_text("Alex Example, alex@example.com\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert scan.run(["--path", str(tree), "--denylist", str(no_denylist)]) == 0
    (tree / "docs" / "leak.md").write_text("x\n" + FAKE_SECRETS["anthropic-key"] + "\n", encoding="utf-8")
    assert scan.run(["--path", str(tree), "--denylist", str(no_denylist)]) == 1
    out = capsys.readouterr()
    assert "docs/leak.md:2  [secret] anthropic-key" in out.out
    assert FAKE_SECRETS["anthropic-key"] not in out.out + out.err  # never prints matched values


def test_path_not_found_is_usage_error(tmp_path: Path, no_denylist: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert scan.run(["--path", str(tmp_path / "missing"), "--denylist", str(no_denylist)]) == 3


def test_path_mode_in_repo_respects_gitignore_but_not_for_named_files(repo: Path, no_denylist: Path) -> None:
    (repo / ".gitignore").write_text("*.log\n", encoding="utf-8")
    (repo / "sub").mkdir()
    (repo / "sub" / "ok.md").write_text("fine\n", encoding="utf-8")
    (repo / "sub" / "debug.log").write_text(FAKE_SECRETS["github-token"] + "\n", encoding="utf-8")
    assert scan.run(["--path", str(repo / "sub"), "--denylist", str(no_denylist)]) == 0
    assert scan.run(["--path", str(repo / "sub" / "debug.log"), "--denylist", str(no_denylist)]) == 1


def test_path_mode_sibling_with_common_prefix(repo: Path, tmp_path: Path, no_denylist: Path) -> None:
    sibling = tmp_path / "proj2"  # shares the "proj" prefix with the repository path
    sibling.mkdir()
    (sibling / "notes.txt").write_text(FAKE_SECRETS["google-api-key"] + "\n", encoding="utf-8")
    assert scan.run(["--path", str(sibling), "--denylist", str(no_denylist)]) == 1


def test_staged_mode(repo: Path, no_denylist: Path) -> None:
    deny = ["--denylist", str(no_denylist)]
    (repo / "README.md").write_text("Agentic Job Search\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    assert scan.run(["--staged", *deny]) == 0
    (repo / "untracked.txt").write_text(FAKE_SECRETS["slack-token"] + "\n", encoding="utf-8")
    assert scan.run(["--staged", *deny]) == 0  # not staged, not scanned
    _git(repo, "add", "untracked.txt")
    assert scan.run(["--staged", *deny]) == 1
    _git(repo, "rm", "-q", "--cached", "untracked.txt")
    (repo / ".env").write_text("X=1\n", encoding="utf-8")
    _git(repo, "add", ".env")
    assert scan.run(["--staged", *deny]) == 1  # forbidden file name


def test_history_mode_finds_removed_secrets_and_commit_metadata(repo: Path, no_denylist: Path) -> None:
    deny = ["--denylist", str(no_denylist)]
    (repo / "README.md").write_text("Agentic Job Search\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-q", "-m", "docs: readme")
    assert scan.run(["--history", *deny]) == 0
    (repo / "config.txt").write_text(FAKE_SECRETS["aws-access-key"] + "\n", encoding="utf-8")
    _git(repo, "add", "config.txt")
    _git(repo, "commit", "-q", "-m", "chore: config")
    _git(repo, "rm", "-q", "config.txt")
    _git(repo, "commit", "-q", "-m", "chore: remove config")
    assert scan.run(["--staged", *deny]) == 0  # the working state is clean …
    assert scan.run(["--history", *deny]) == 1  # … but history still holds the secret


def test_history_mode_checks_commit_messages(repo: Path, no_denylist: Path, capsys) -> None:
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    _git(repo, "add", "a.txt")
    _git(repo, "commit", "-q", "-m", "fix: reported by " + BLOCKED_EMAIL)
    assert scan.run(["--history", "--denylist", str(no_denylist)]) == 1
    assert "[personal-data] email-address" in capsys.readouterr().out


def test_staged_mode_outside_git_is_usage_error(tmp_path: Path, no_denylist: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert scan.run(["--staged", "--denylist", str(no_denylist)]) == 3


def test_ajs_privacy_scan_command(tmp_path: Path, no_denylist: Path, monkeypatch, capsys) -> None:
    """`ajs privacy scan` follows the CLI exit-code convention (2 = blocked) and never prints values."""
    from ajs.cli import main

    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / "ok.md").write_text("Alex Example\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main(["privacy", "scan", "--path", str(tree), "--denylist", str(no_denylist)]) == 0
    (tree / "leak.md").write_text(FAKE_SECRETS["github-token"] + "\n", encoding="utf-8")
    capsys.readouterr()
    assert main(["privacy", "scan", "--json", "--path", str(tree), "--denylist", str(no_denylist)]) == 2
    out = capsys.readouterr().out
    assert '"blocking": 1' in out and '"rule": "github-token"' in out
    assert FAKE_SECRETS["github-token"] not in out
    assert main(["privacy", "scan", "--path", str(tmp_path / "missing"), "--denylist", str(no_denylist)]) == 1
