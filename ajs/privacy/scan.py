"""Privacy and secret scanner for the repository.

Standalone (stdlib only) so the git pre-commit hook can run it without a
virtual environment. Also exposed as ``ajs privacy scan``.

It never prints matched values: findings show file, line, category and the
rule that fired, so the scan output itself cannot leak a secret.

Modes:
  --staged          scan files staged for commit (index content)
  --path P          scan a file or directory tree (default: tracked files)
  --history         scan every blob reachable from any ref (full git history)

Denylist (optional, kept outside the repository): one entry per line.
  !text   block   (case-insensitive substring)
  ?text   warn    (case-insensitive, whole-word)
  =text   allow   (substring masked before matching, e.g. the public repo URL)
  # ...   comment
Resolution order: --denylist, $AJS_PRIVACY_DENYLIST, `git config ajs.denylist`.

Exit codes: 0 = no blocking findings, 1 = blocking findings, 3 = usage error.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

# --------------------------------------------------------------------------- rules

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY")),
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b")),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}")),
    ("openai-key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{32,}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("sk-hex-api-key", re.compile(r"\bsk_[a-f0-9]{40,}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    (
        "hardcoded-password",
        re.compile(
            r"(?i)\b(?:password|passwd|haslo|hasło|secret|api[_-]?key|token)\b\s*[:=]\s*['\"][^'\"\s]{6,}['\"]"
        ),
    ),
]

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@([A-Za-z0-9\-]+\.)+[A-Za-z]{2,}\b")
ALLOWED_EMAIL_DOMAINS = (
    "example.com",
    "example.org",
    "example.net",
    ".example",
    "users.noreply.github.com",
    "noreply.github.com",
    "anthropic.com",
)
PHONE_RE = re.compile(r"(?<![\w+])\+(?!00[\s\d])\d{1,3}[\s\-]?\(?\d{2,4}\)?(?:[\s\-]?\d{2,4}){2,4}\b")
HOME_PATH_RE = re.compile(r"(?:/home/|/Users/|C:\\Users\\)([A-Za-z0-9._\-]+)")
ALLOWED_HOME_USERS = {"user", "username", "you", "me", "example", "runner", "tester", "alex", "<user>", "USER", "$USER"}

FORBIDDEN_FILE_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("database-file", re.compile(r"\.(?:db|sqlite|sqlite3)(?:-wal|-shm|-journal)?$")),
    ("env-file", re.compile(r"(?:^|/)\.env(?:\.[^/]*)?$")),
    ("key-file", re.compile(r"\.(?:pem|key|p12|pfx)$|(?:^|/)id_(?:rsa|ed25519|ecdsa)")),
    ("browser-profile", re.compile(r"(?:^|/)browser-profile/")),
    ("cookies", re.compile(r"(?i)cookies")),
    ("session-log", re.compile(r"\.jsonl$")),
    ("local-claude-settings", re.compile(r"(?:^|/)\.claude/settings\.local\.json$|(?:^|/)CLAUDE\.local\.md$")),
    ("office-document", re.compile(r"(?i)\.(?:docx?|odt|rtf|pages)$")),
    ("mail-or-calendar", re.compile(r"(?i)\.(?:eml|mbox|msg|ics)$")),
    ("data-home-folder", re.compile(r"(?:^|/)(?:drafts|artifacts|backups|browser-profile)/")),
    ("private-profile", re.compile(r"(?:^|/)(?:profile|master-cv)\.ya?ml$")),
]
# Fictional candidates and test fixtures may carry profile and master-CV files.
FICTIONAL_PREFIXES = ("examples/", "tests/")

BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".woff", ".woff2", ".ttf", ".zip", ".gz"}
SKIP_CONTENT = {"uv.lock"}
MAX_BYTES = 2_000_000


@dataclass
class Finding:
    path: str
    line: int
    category: str
    rule: str
    blocking: bool

    def render(self) -> str:
        level = "BLOCK" if self.blocking else "warn "
        loc = f"{self.path}:{self.line}" if self.line else self.path
        return f"{level} {loc}  [{self.category}] {self.rule}"


# --------------------------------------------------------------------------- denylist


@dataclass
class Denylist:
    block: list[str]
    warn: list[re.Pattern[str]]
    allow: list[str]

    @classmethod
    def load(cls, path: Path | None) -> "Denylist":
        block: list[str] = []
        warn: list[re.Pattern[str]] = []
        allow: list[str] = []
        if path and path.is_file():
            for raw in path.read_text(encoding="utf-8").splitlines():
                if not raw.strip() or raw.startswith("#"):
                    continue
                kind, text = raw[0], raw[1:].strip()
                if not text:
                    continue
                if kind == "!":
                    block.append(text.lower())
                elif kind == "?":
                    warn.append(re.compile(r"(?<!\w)" + re.escape(text) + r"(?!\w)", re.IGNORECASE))
                elif kind == "=":
                    allow.append(text.lower())
        return cls(block, warn, allow)


def resolve_denylist(cli_value: str | None, repo: Path | None) -> Path | None:
    if cli_value:
        return Path(cli_value).expanduser()
    env = os.environ.get("AJS_PRIVACY_DENYLIST")
    if env:
        return Path(env).expanduser()
    if repo is not None:
        try:
            out = subprocess.run(
                ["git", "-C", str(repo), "config", "--get", "ajs.denylist"],
                capture_output=True,
                text=True,
                check=False,
            ).stdout.strip()
            if out:
                return Path(out).expanduser()
        except OSError:
            pass
    return None


# --------------------------------------------------------------------------- scanning


def scan_text(path: str, text: str, deny: Denylist) -> list[Finding]:
    findings: list[Finding] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        low = line.lower()
        masked = low
        for a in deny.allow:
            masked = masked.replace(a, " " * len(a))
        for rule, pattern in SECRET_PATTERNS:
            if pattern.search(line):
                findings.append(Finding(path, lineno, "secret", rule, True))
        for m in EMAIL_RE.finditer(line):
            local, domain = m.group(0).lower().split("@", 1)
            if local == "git":
                continue  # SSH remote such as git@github.com:org/repo.git, not a mailbox
            if not any(domain == d.lstrip(".") or domain.endswith(d if d.startswith(".") else "." + d) or domain == d
                       for d in ALLOWED_EMAIL_DOMAINS):
                findings.append(Finding(path, lineno, "personal-data", "email-address", True))
        if PHONE_RE.search(line):
            findings.append(Finding(path, lineno, "personal-data", "phone-number", False))
        for m in HOME_PATH_RE.finditer(line):
            if m.group(1) not in ALLOWED_HOME_USERS:
                findings.append(Finding(path, lineno, "private-path", "absolute-home-path", True))
        for idx, entry in enumerate(deny.block, start=1):
            if entry in masked:
                findings.append(Finding(path, lineno, "denylist", f"block-entry-{idx}", True))
        for idx, pattern in enumerate(deny.warn, start=1):
            if pattern.search(masked):
                findings.append(Finding(path, lineno, "denylist", f"warn-entry-{idx}", False))
    return findings


def scan_name(path: str) -> list[Finding]:
    findings = []
    posix = str(PurePosixPath(path))
    for rule, pattern in FORBIDDEN_FILE_RULES:
        if rule == "private-profile" and posix.startswith(FICTIONAL_PREFIXES):
            continue
        if pattern.search(posix):
            findings.append(Finding(path, 0, "forbidden-file", rule, True))
    return findings


def scan_blob(path: str, data: bytes, deny: Denylist) -> list[Finding]:
    findings = scan_name(path)
    suffix = PurePosixPath(path).suffix.lower()
    if PurePosixPath(path).name in SKIP_CONTENT or len(data) > MAX_BYTES:
        return findings
    if suffix in BINARY_SUFFIXES or b"\x00" in data[:4096]:
        # Binary content: only check embedded text for secrets/denylist (e.g. PNG tEXt chunks).
        text = data.decode("latin-1")
        findings += [f for f in scan_text(path, text, deny) if f.category in {"secret", "denylist"}]
        for f in findings:
            f.line = 0
        return findings
    return findings + scan_text(path, data.decode("utf-8", errors="replace"), deny)


def _git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True).stdout


def repo_root(start: Path) -> Path | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(start), "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True
        ).stdout.strip()
        return Path(out)
    except (subprocess.CalledProcessError, OSError):
        return None


def iter_staged(repo: Path):
    names = _git(repo, "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").split(b"\0")
    for raw in names:
        if raw:
            name = raw.decode()
            yield name, _git(repo, "show", f":{name}")


def iter_tracked(repo: Path, base: Path):
    names = _git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", str(base)).split(b"\0")
    for raw in names:
        if raw:
            p = repo / raw.decode()
            if p.is_file():
                yield raw.decode(), p.read_bytes()


def iter_tree(base: Path):
    if base.is_file():
        yield str(base), base.read_bytes()
        return
    for p in sorted(base.rglob("*")):
        if p.is_file() and ".git" not in p.parts and ".venv" not in p.parts and "__pycache__" not in p.parts:
            yield str(p.relative_to(base)), p.read_bytes()


def iter_history(repo: Path):
    seen: set[str] = set()
    lines = _git(repo, "rev-list", "--all", "--objects").decode().splitlines()
    for line in lines:
        parts = line.split(" ", 1)
        if len(parts) != 2:
            continue
        sha, name = parts
        if sha in seen:
            continue
        kind = _git(repo, "cat-file", "-t", sha).decode().strip()
        if kind != "blob":
            continue
        seen.add(sha)
        yield f"{name} ({sha[:10]})", _git(repo, "cat-file", "-p", sha)
    # commit messages and author identities
    log = _git(repo, "log", "--all", "--format=%H%x00%an <%ae>%x00%cn <%ce>%x00%B%x1e").decode(errors="replace")
    for entry in log.split("\x1e"):
        entry = entry.strip()
        if entry:
            sha = entry.split("\x00", 1)[0]
            # NUL separators would make scan_blob treat the entry as binary (secrets only).
            yield f"commit {sha[:10]}", entry.replace("\x00", "\n").encode()


class ScanError(Exception):
    """The scan could not run (not a git repository, path not found)."""


def collect(
    *, staged: bool = False, history: bool = False, path: str | None = None, denylist: str | None = None
) -> tuple[int, list[Finding], Denylist]:
    """Scan one source and return ``(items scanned, findings, denylist used)``."""
    cwd = Path.cwd()
    repo = repo_root(cwd)
    deny = Denylist.load(resolve_denylist(denylist, repo))

    if staged or history:
        if repo is None:
            raise ScanError("not inside a git repository")
        source = iter_staged(repo) if staged else iter_history(repo)
    elif path:
        base = Path(path).expanduser().resolve()
        if not base.exists():
            raise ScanError(f"path not found: {path}")
        # Inside the repository a directory is scanned like git sees it (ignored files skipped);
        # an explicitly named file, or anything outside the repository, is scanned as is.
        inside_repo = repo is not None and (base == repo.resolve() or repo.resolve() in base.parents)
        source = iter_tracked(repo, base) if inside_repo and base.is_dir() else iter_tree(base)
    else:
        source = iter_tracked(repo, repo) if repo else iter_tree(cwd)

    findings: list[Finding] = []
    files = 0
    for name, data in source:
        files += 1
        findings += scan_blob(name, data, deny)
    return files, findings, deny


def summary_line(files: int, findings: list[Finding], deny: Denylist) -> str:
    blocking = sum(1 for f in findings if f.blocking)
    denylist_state = f"denylist: {len(deny.block)} block / {len(deny.warn)} warn" if deny.block or deny.warn else "denylist: none"
    return f"privacy scan: {files} item(s), {blocking} blocking, {len(findings) - blocking} warning(s); {denylist_state}"


def add_arguments(ap: argparse.ArgumentParser) -> None:
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--staged", action="store_true", help="scan the git index (pre-commit)")
    mode.add_argument("--history", action="store_true", help="scan all blobs and commit metadata in git history")
    mode.add_argument("--path", help="scan a file or directory (default: tracked + untracked-not-ignored files)")
    ap.add_argument("--denylist", help="private denylist file (kept outside the repository)")
    ap.add_argument("--quiet", action="store_true", help="print only the summary line")


def run(argv: list[str] | None = None) -> int:
    """Standalone entry point (pre-commit hook): exit 0 clean, 1 blocking findings, 3 scan error."""
    ap = argparse.ArgumentParser(prog="scan.py", description=__doc__.split("\n\n")[0])
    add_arguments(ap)
    args = ap.parse_args(argv)
    try:
        files, findings, deny = collect(staged=args.staged, history=args.history, path=args.path, denylist=args.denylist)
    except ScanError as exc:
        print(f"privacy scan: {exc}", file=sys.stderr)
        return 3
    if not args.quiet:
        for f in findings:
            print(f.render())
    print(summary_line(files, findings, deny), file=sys.stderr)
    return 1 if any(f.blocking for f in findings) else 0


if __name__ == "__main__":
    sys.exit(run())
