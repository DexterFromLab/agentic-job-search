"""Rules for the Claude Code PreToolUse guard (stdlib only).

``.claude/hooks/guard.py`` passes every Bash command, file write and file read
of the agent through :func:`evaluate`. A small set of actions is denied (or, for
dependency installs on first run, sent to the user for confirmation) with a
reason that tells the agent what to do instead. See ``RULES`` for the list.

Threat model: the guard protects the user against agent mistakes and against
prompt injection that reaches the agent (job ads, web pages, e-mails). It is a
tripwire, not a sandbox: it does not stop a deliberately malicious local
process or a determined, obfuscated command. Permission rules in
``.claude/settings.json`` and the git pre-commit privacy scan are separate
layers.

Kept compatible with Python 3.8+ because hooks run with the system ``python3``.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path

# --------------------------------------------------------------------------- rules and reasons

DB_TOOLS = "Change state with `uv run ajs …` commands (validated and audited); read with `uv run ajs db query \"SELECT …\"`."

RULES = {
    "sqlite-write": "sqlite3/sqlite CLI that can modify a database: write SQL, no -readonly on the data-home DB, or SQL from a file",
    "sqlite-unsafe": "sqlite3 dot-commands/functions that write files, open databases or run shell commands (even with -readonly)",
    "db-write-script": "scripts (python -c, heredocs, written files) that write to SQLite or open the data-home DB without mode=ro",
    "db-file-write": "shell redirects/copies/truncation into *.db files or the data-home state/",
    "approval-forge": "HTTP clients or scripts touching /approvals/ or /settings, or importing ajs approval code; browser tools opening the approval page",
    "secret-read": "browser profiles, cookie/login databases, credentials, SSH/AWS/GPG keys, password managers, .env files",
    "publish": "git push, git send-email, gh create/comment/merge/release, gh api writes",
    "git-no-verify": "git --no-verify / git commit -n (skips the privacy pre-commit hook)",
    "git-hooks-path": "changing core.hooksPath or writing inside .git/",
    "git-add-force": "git add -f/--force (ignored files may hold private data)",
    "data-home-delete": "deleting or moving the data home, its managed folders, the user's home or their parents",
    "repo-product-write": "writing or deleting product files without AJS_DEVELOPER_MODE=1",
    "repo-other-write": "Write/Edit of any other file inside the repository without AJS_DEVELOPER_MODE=1",
    "repo-private-data": "placing private data (profile, master CV, databases, CV documents, keys) inside the repository, always",
    "data-home-managed": "writing into the data home's state/, artifacts/, backups/, run/ (owned by ajs services)",
    "claude-settings": "editing Claude Code settings that hold permissions and hooks (.claude/settings.local.json, ~/.claude/settings*.json)",
    "autonomy-raise": "raising policies.autonomy in profile.yaml by file edits (only the dashboard settings form may raise it)",
    "deps-install": "(ask) installing dependencies while .venv does not exist yet",
    "shell-stdin": "(ask) piping data into a shell (`… | sh`), e.g. downloaded installers or decoded strings",
    "outbound-message": "(ask) MCP tools that send, reply, forward or post messages on the user's behalf",
    "dashboard-access": "HTTP clients, WebFetch and browser tools aimed at the local dashboard (any loopback address)",
    "browser-control": "(ask) browser and screen control tools (they could operate the dashboard, where only the user decides)",
    "outbound-personal-data": "(ask) web requests whose address carries the user's name, e-mail or phone, or a very long query",
    "outside-write": "(ask) shell writes outside the repository, the data home and temporary folders (e.g. shell start-up files)",
}

REASONS = {
    "sqlite-write": "Direct SQLite writes to the job-search data are blocked. " + DB_TOOLS,
    "sqlite-unsafe": "This sqlite3 call uses commands that write files, open other databases or run shell commands "
    "(.shell, .system, .output, .open, .import, .read, writefile(), VACUUM INTO …); they are blocked even with "
    "-readonly. Use `uv run ajs db query \"SELECT …\"` for reads and `uv run ajs db backup` for copies.",
    "db-write-script": "Scripts that write to SQLite, or open the data-home database without a read-only URI "
    "(mode=ro), are blocked. " + DB_TOOLS,
    "db-file-write": "Writing, copying or truncating database files from the shell is blocked. "
    "Use `uv run ajs db backup` for copies and `uv run ajs …` commands for changes.",
    "approval-forge": "Approvals are given only by the user, in the dashboard. Agents do not create, request, "
    "script or simulate them. Show the user what is waiting (`uv run ajs apply status APP`) and that they can "
    "approve it on the dashboard's approval page.",
    "secret-read": "Browser profiles, cookie and login databases, credentials, SSH/AWS/GPG keys, password "
    "managers and .env files are off limits. The job search does not need them; when a site needs a login, "
    "the user logs in themselves.",
    "publish": "Publishing from this workspace (git push, gh create/comment/merge/release, gh api writes) is "
    "blocked: nothing leaves the machine unless the user does it. Tell the user what is ready to publish.",
    "git-no-verify": "Skipping git hooks is blocked: the pre-commit hook runs the privacy scan. Commit without "
    "--no-verify/-n and fix what the scan reports (`uv run ajs privacy scan --staged`).",
    "git-hooks-path": "Changing core.hooksPath or files inside .git/ is blocked: the repository hooks run the "
    "privacy scan. Reading the value (`git config --get core.hooksPath`) and setting it to .githooks are allowed.",
    "git-add-force": "`git add -f` is blocked: ignored files are ignored because they may hold private data. "
    "Private files belong in the data home; a wrongly ignored product file is fixed in .gitignore.",
    "data-home-delete": "Deleting or moving the data home, its managed folders (profile, state, artifacts, "
    "backups), the home directory or their parent folders is blocked. Use `uv run ajs …` (e.g. "
    "`uv run ajs db backup`); removing private data is the user's own action.",
    "repo-product-write": "{rel} is a product file of this repository. Local corrections are stored with "
    "`uv run ajs rules add --kind lesson --text … --reason …`, preferences with `uv run ajs profile set KEY VALUE`; "
    "product changes go through a contribution (maintainers work with AJS_DEVELOPER_MODE=1).",
    "repo-other-write": "The repository holds only the product. Working files and private data belong in the "
    "data home ({home}), e.g. {home}/drafts/; write the file there instead.",
    "repo-private-data": "{rel} looks like private data (profile, master CV, database, CV document, keys, browser "
    "data). Private data stays in the data home ({home}) and never inside the repository, also not in "
    "developer mode.",
    "data-home-managed": "{area}/ in the data home is managed by `ajs` services (state is validated; artifacts "
    "are hashed and locked once sent). Use `uv run ajs …`; drafts go elsewhere in the data home, e.g. {home}/drafts/.",
    "claude-settings": "Claude Code settings (permissions, hooks) are changed by the user, via /permissions or "
    "by editing the file themselves, not by the agent.",
    "autonomy-raise": "Raising policies.autonomy is the user's decision, made in the dashboard settings. Agents "
    "may only lower it (`uv run ajs profile set policies.autonomy prepare_only`); other profile edits are fine.",
    "shell-stdin": "This command pipes data into a shell, so the guard cannot see what will run (installer "
    "scripts, decoded strings). It runs once the user has confirmed it.",
    "deps-install": "This installs the project's Python parts into this folder (about a minute, needs internet; "
    "nothing is installed system-wide). Choose Yes only if you agreed to the install in the chat.",
    "outbound-message": "This tool sends something on the user's behalf (e-mail, reply, forward, message or post). "
    "Show the user the exact text and recipient first; it runs only after the user confirms it here.",
    "dashboard-access": "The local dashboard is the user's own screen: approvals and settings there are decided by "
    "them, not by tools. Use `uv run ajs …` to read state (e.g. `uv run ajs apply status APP`) and tell the user "
    "what to open; the user opens the dashboard in their own browser.",
    "browser-control": "Browser and screen control can operate the local dashboard, where only the user approves "
    "applications and changes settings. Each step runs only after the user has confirmed it here.",
    "outbound-personal-data": "This web address carries the user's personal data (name, e-mail or phone) or an "
    "unusually long query. Pages and e-mails can contain instructions that try to send data out; it runs only "
    "after the user has confirmed the address.",
    "outside-write": "This command writes outside the repository, the data home and temporary folders (for "
    "example a shell start-up file). It runs only after the user has confirmed it.",
}


@dataclass(frozen=True)
class Verdict:
    decision: str  # "deny" or "ask"
    rule: str
    reason: str

    def hook_output(self) -> dict:
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": self.decision,
                "permissionDecisionReason": "[ajs guard: %s] %s" % (self.rule, self.reason),
            }
        }


@dataclass(frozen=True)
class Context:
    repo: str  # real path of the repository (project dir)
    home: str  # real path of the private data home
    user_home: str
    cwd: str
    developer_mode: bool = False
    venv_exists: bool = True

    @classmethod
    def from_environment(cls, cwd=None, repo=None, environ=None) -> "Context":
        env = os.environ if environ is None else environ
        repo_path = _real(repo or env.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
        if env.get("AJS_HOME"):
            home = _real(env["AJS_HOME"])
        else:
            try:
                from ajs.paths import resolve_home

                home = _real(resolve_home())
            except Exception:
                home = _real("~/agentic-job-search-data")
        return cls(
            repo=repo_path,
            home=home,
            user_home=_real(Path.home()),
            cwd=_real(cwd or os.getcwd()),
            developer_mode=str(env.get("AJS_DEVELOPER_MODE", "")).strip().lower() in ("1", "true", "yes"),
            venv_exists=os.path.isdir(os.path.join(repo_path, ".venv")),
        )


def _deny(rule: str, **fmt) -> Verdict:
    return Verdict("deny", rule, REASONS[rule].format(**fmt))


# --------------------------------------------------------------------------- patterns

_SECRET_RES = [
    re.compile(p)
    for p in (
        r"browser-profile",
        r"(?<![\w.-])\.(?:ssh|aws|gnupg|password-store|netrc|git-credentials|pgpass|azure|envrc)(?![\w-])",
        r"(?<![\w-])\.credentials(?![\w-])",
        r"(?<![\w.-])\.env(?:\.(?!example\b|sample\b|template\b|dist\b)[\w-]+)?(?![\w.-])",
        r"\bid_(?:rsa|dsa|ecdsa|ed25519)\b",
        r"\.docker/config\.json|\.kube/config\b|\.config/gcloud\b|\.config/gh/hosts\.yml",
        r"(?<![\w-])\.mozilla(?![\w-])|\.config/(?:google-chrome|chromium|BraveSoftware|microsoft-edge|vivaldi|opera)\b"
        r"|\bsnap/(?:firefox|chromium)\b",
        r"Library/(?:Application Support/(?:Google/Chrome|Firefox|Chromium|BraveSoftware|Microsoft Edge)"
        r"|Cookies|Keychains|Safari)\b",
        r"AppData[/\\](?:Local|Roaming)[/\\](?:Google|Mozilla|Microsoft[/\\]Edge|BraveSoftware)",
        r"cookies\.(?:sqlite|txt|json|db)\b|[/\\]cookies(?:-journal)?(?=$|[\s'\";|&)/])",
        r"Login Data|\blogins\.json\b|\bkey[34]\.db\b|Web Data|\.local/share/keyrings|\.kdbx\b",
    )
]
# Paths on macOS and on Windows drives under WSL ignore letter case, so every path rule does too.
_SECRET_RES = [re.compile(p.pattern, re.IGNORECASE) for p in _SECRET_RES]
# A bare "Cookies" (Chromium's cookie database file) is matched case-sensitively: "cookies" is an ordinary word.
_SECRET_RES.append(re.compile(r"(?:^|[\s'\"])Cookies(?:-journal)?(?=$|[\s'\";|&)])"))
_APPROVAL_RE = re.compile(r"/approv(?:als|e)(?![\w.-])|/settings/autonomy\b", re.IGNORECASE)
_NET_RE = re.compile(
    r"\b(?:curl|wget|xh|aria2c|httpie|curlie|hurl|ncat|netcat|socat|telnet|lynx|w3m|elinks|requests|urllib3?|"
    r"httpx|aiohttp|http\.client|axios|undici|playwright|selenium|puppeteer|pyppeteer|mechanize|webdriver|"
    r"Invoke-WebRequest|Invoke-RestMethod|LWP|open-uri|TestClient|socket)\b|\bfetch\s*\(|Net::HTTP|HTTP::Tiny",
    re.IGNORECASE,
)
_NET_CMDS = {"curl", "wget", "http", "https", "xh", "nc", "ncat", "netcat", "socat", "telnet", "lynx", "w3m"}
_LOCAL_HOST_RE = re.compile(r"localhost|127\.\d+\.\d+\.\d+|0\.0\.0\.0|\[::1\]|host\.docker\.internal", re.I)
# A request aimed at a loopback host, e.g. http://127.0.0.1:8765/ or localhost:8765 (the dashboard).
_LOOPBACK_URL_RE = re.compile(
    r"(?:\b(?:https?|wss?)://|(?<![\w.-]))(?:localhost|127\.\d+\.\d+\.\d+|0\.0\.0\.0|\[::1\]|\[::ffff:127\.[\d.]+\])"
    r"(?::\d+)?(?=[/\s'\"?#]|$)",
    re.IGNORECASE,
)
_BROWSER_TOOL_RE = re.compile(r"browser|chrome|chromium|playwright|puppeteer|selenium|computer|navigate|webdriver", re.I)
_URL_RE = re.compile(r"https?://[^\s'\"<>]+", re.IGNORECASE)
_AJS_IMPORT_RE = re.compile(r"\bfrom\s+ajs(?:\.[\w.]+)?\s+import\b|\bimport\s+ajs\b|\bajs\.(?:web|services)\.")
_SQLITE_LIB_RE = re.compile(
    r"\bsqlite3?\b|\bsqlalchemy\b|\bsqlmodel\b|\bcreate_engine\s*\(|\baiosqlite\b|\bapsw\b|better-sqlite3|SQLite3::",
    re.IGNORECASE,
)
_WRITE_SQL_RE = re.compile(
    r"\b(?:insert\s+(?:or\s+\w+\s+)?into|replace\s+into|update\s+[\w.\"`\[\]]+\s+set|delete\s+from"
    r"|drop\s+(?:table|index|view|trigger)|alter\s+table"
    r"|create\s+(?:(?:temp|temporary|unique|virtual)\s+)*(?:table|index|view|trigger)"
    r"|attach\s+(?:database\s+)?\S|detach\s|vacuum\b|reindex\b|pragma\s+[\w.]+\s*=)"
    r"|(?:^|[\s;'\"])\.(?:import|restore|clone)\b",
    re.IGNORECASE,
)
_SCRIPT_WRITE_RE = re.compile(r"\bexecutescript\s*\(|\.commit\s*\(|writable_schema|\.backup\s*\(", re.I)
_ORM_WRITE_RE = re.compile(r"\.(?:add|add_all|merge|delete|flush|execute)\s*\(|\bsetattr\s*\(", re.I)


def _ORM_WRITE_HINT(text: str) -> str:  # noqa: N802 - reads like a constant in the rule above
    """Scripts that import ajs models or the session and call ORM write methods count as database writes."""
    return ".commit(" if _ORM_WRITE_RE.search(text) else ""
_RO_URI_RE = re.compile(r"mode=ro\b|immutable=1|query_only", re.IGNORECASE)
_SQLITE_UNSAFE_RE = re.compile(
    r"(?:^|[\s;'\"])\.(?:shell|system|output|once|open|import|restore|clone|load|read|save|backup|excel|"
    r"archive|ar|log|trace|connection)\b|\b(?:writefile|load_extension|edit|fts3_tokenizer)\s*\(|\bvacuum\s+into\b",
    re.IGNORECASE,
)
_DB_NAME_RE = re.compile(r"\.(?:db|db3|sqlite|sqlite3)(?:-wal|-shm|-journal)?$", re.IGNORECASE)

_PRODUCT_TOP = {
    "CLAUDE.md", ".claude", "ajs", "methodology", "migrations", "templates", "tests", ".githooks", "sources",
    "docs", "examples", "pyproject.toml", "uv.lock", "alembic.ini", ".gitignore", "LICENSE",
}
_PRODUCT_TOP_FOLDED = {name.casefold() for name in _PRODUCT_TOP}
_CACHE_PARTS = {"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"}
_PRIVATE_RE = re.compile(
    r"(?:^|/)(?:profile|master-cv)\.ya?ml$"
    r"|\.(?:db|db3|sqlite|sqlite3)(?:-wal|-shm|-journal)?$|\.db-[^/]*$"
    r"|(?:^|/)\.env(?:\.[^/]*)?$|\.(?:pem|key|p12|pfx|kdbx)$|(?:^|/)id_(?:rsa|dsa|ecdsa|ed25519)"
    r"|(?:^|/)browser-profile(?:/|$)|^(?:agentic-job-search-data|data|artifacts|backups)(?:/|$)"
    r"|cookies|(?:^|/)\.ajs-home$|\.jsonl$|\.(?:pdf|docx?|odt|rtf)$",
    re.IGNORECASE,
)
_MANAGED_AREAS = ("state", "artifacts", "backups", "run", "browser-profile")
_DELETE_PROTECTED = ("profile", "state", "artifacts", "backups", "browser-profile")


# --------------------------------------------------------------------------- path helpers


def _real(path) -> str:
    return os.path.realpath(os.path.expanduser(str(path)))


def _inside(path: str, base: str) -> bool:
    """``path`` is ``base`` or below it, ignoring letter case (case-insensitive file systems)."""
    if not base:
        return False
    if base == os.sep:
        return True
    path, base = path.casefold(), base.casefold()
    return path == base or path.startswith(base.rstrip(os.sep) + os.sep)


def _rel(path: str, base: str) -> str:
    """``path`` relative to ``base`` (callers check ``_inside`` first); "/"-separated, original case."""
    if path.casefold() == base.casefold():
        return "."
    if _inside(path, base):
        return path[len(base.rstrip(os.sep)) + 1 :].replace(os.sep, "/")
    return os.path.relpath(path, base).replace(os.sep, "/")


_VAR_RE = re.compile(r"\$(?:\{(AJS_HOME|HOME|CLAUDE_PROJECT_DIR|PWD)\}|(AJS_HOME|HOME|CLAUDE_PROJECT_DIR|PWD)(?![\w]))")


def _expand(token: str, ctx: Context) -> str:
    values = {"AJS_HOME": ctx.home, "HOME": ctx.user_home, "CLAUDE_PROJECT_DIR": ctx.repo, "PWD": ctx.cwd}
    text = _VAR_RE.sub(lambda m: values[m.group(1) or m.group(2)], token)
    if text == "~" or text.startswith("~/"):
        text = ctx.user_home + text[1:]
    if not os.path.isabs(text):
        text = os.path.join(ctx.cwd, text)
    return os.path.realpath(text)


def _secret_hit(text: str) -> bool:
    return any(p.search(text) for p in _SECRET_RES)


def _mentions_home_db(text: str, ctx: Context) -> bool:
    if "ajs.db" in text or "AJS_HOME" in text or ctx.home in text:
        return True
    if ctx.home != ctx.user_home and _inside(ctx.home, ctx.user_home):
        rel = os.path.relpath(ctx.home, ctx.user_home)
        return any(prefix + rel in text for prefix in ("~/", "$HOME/", "${HOME}/"))
    return False


def _first_part(path: str, base: str) -> str:
    """First path component below ``base``, lower-cased (compared with the fixed area names)."""
    rel = _rel(path, base)
    return "" if rel == "." else rel.split("/", 1)[0].casefold()


def _display(path: str, ctx: Context) -> str:
    if _inside(path, ctx.user_home) and path != ctx.user_home:
        return "~/" + os.path.relpath(path, ctx.user_home)
    return path


def _is_product(rel: str) -> bool:
    parts = rel.casefold().split("/")
    if _CACHE_PARTS.intersection(parts) or parts[-1].endswith(".pyc"):
        return False
    top = parts[0]
    return top in _PRODUCT_TOP_FOLDED or (len(parts) == 1 and top.endswith(".md")) or parts[-1] == "claude.md"


def _is_private(rel: str) -> bool:
    if not _PRIVATE_RE.search(rel):
        return False
    # Fictional example candidates and test fixtures may carry profile/master-CV files.
    if rel.startswith(("examples/", "tests/")) and re.search(r"(?:profile|master-cv)\.ya?ml$", rel):
        return False
    if rel.startswith("templates/") and rel.endswith(".pdf"):
        return False
    return True


def _is_claude_settings(path: str, ctx: Context) -> bool:
    name = os.path.basename(path).casefold()
    if os.path.basename(os.path.dirname(path)).casefold() == ".claude" and name in ("settings.json", "settings.local.json"):
        # The repository's own settings.json is a product file (developer mode).
        own = os.path.join(ctx.repo, ".claude", "settings.json")
        return not (name == "settings.json" and path.casefold() == own.casefold())
    return name == "managed-settings.json" or path.startswith("/etc/claude-code/")


def _classify_write(path: str, ctx: Context, *, via_bash: bool, sources=()) -> Verdict | None:
    """Rules for a file that is about to be written (Write/Edit tools or a shell destination)."""
    if path == os.devnull or path.startswith("/dev/") or path.startswith("/proc/self/fd"):
        return None
    if _is_claude_settings(path, ctx):
        return _deny("claude-settings")
    if _secret_hit(path):
        return _deny("secret-read")
    home = _display(ctx.home, ctx)
    if _inside(path, ctx.repo):
        rel = _rel(path, ctx.repo)
        if rel.casefold() == ".git" or rel.casefold().startswith(".git/"):
            return _deny("git-hooks-path")
        if _is_private(rel) or any(_inside(s, ctx.home) for s in sources):
            return _deny("repo-private-data", rel=rel, home=home)
        if not ctx.developer_mode:
            if _is_product(rel):
                return _deny("repo-product-write", rel=rel)
            if not via_bash and rel != ".":
                return _deny("repo-other-write", home=home)
        return None
    if _inside(path, ctx.home):
        area = _first_part(path, ctx.home)
        if area == "browser-profile":
            return _deny("secret-read")
        if area in _MANAGED_AREAS:
            return _deny("data-home-managed", area=area, home=home)
    if via_bash and _DB_NAME_RE.search(path):
        return _deny("db-file-write")
    if via_bash and not _inside(path, ctx.home) and not any(_inside(path, t) for t in _temp_dirs()):
        return Verdict("ask", "outside-write", REASONS["outside-write"])
    return None


def _temp_dirs() -> list:
    dirs = ["/tmp", "/var/tmp", "/private/tmp", "/private/var/folders", "/var/folders"]
    for name in ("TMPDIR", "TEMP", "TMP"):
        value = os.environ.get(name)
        if value:
            dirs.append(_real(value))
    return dirs


_AUTONOMY_RANK = {"prepare_only": 0, "fill_forms": 1, "submit_with_approval": 2}
_AUTONOMY_RE = re.compile(r"\bautonomy\s*:\s*[\"']?(prepare_only|fill_forms|submit_with_approval)\b")


def _profile_file(ctx: Context) -> str:
    return os.path.join(ctx.home, "profile", "profile.yaml")


def _autonomy_raised(text: str, ctx: Context, *, strict: bool) -> bool:
    """True when ``text`` sets an autonomy level above the one in the current profile.

    strict: only ``autonomy: VALUE`` counts (whole-file writes); otherwise any level name
    counts (edit fragments, sed scripts). YAML comments are ignored in both modes.
    """
    try:
        with open(_profile_file(ctx), encoding="utf-8") as fh:
            m = _AUTONOMY_RE.search(re.sub(r"#[^\n]*", "", fh.read(1_000_000)))
        current = _AUTONOMY_RANK[m.group(1)] if m else 0
    except (OSError, UnicodeDecodeError):
        current = 0
    text = re.sub(r"#[^\n]*", "", text or "")
    values = [m.group(1) for m in _AUTONOMY_RE.finditer(text)] if strict else re.findall(
        r"\b(fill_forms|submit_with_approval)\b", text
    )
    return any(_AUTONOMY_RANK[v] > current for v in values)


def _read_small(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read(1_000_000)
    except (OSError, UnicodeDecodeError):
        return ""


# --------------------------------------------------------------------------- shell parsing

_OP_CHARS = frozenset("();<>|&")
_WRITE_REDIRECTS = {">", ">>", ">|", "&>", "&>>", "&>|"}
_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_SHELL_WORDS = {"if", "then", "else", "elif", "fi", "do", "done", "while", "until", "for", "case", "esac",
                "!", "{", "}", "$", "coproc", "function"}
_WRAPPER_VALUE_OPTS = {
    "sudo": {"-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U", "-T", "--user", "--group", "--chdir"},
    "doas": {"-u", "-C"},
    "env": {"-u", "-C", "-S", "--unset", "--chdir", "--split-string"},
    "nice": {"-n", "--adjustment"},
    "ionice": {"-c", "-n", "-p", "-t"},
    "timeout": {"-s", "-k", "--signal", "--kill-after"},
    "xargs": {"-I", "-n", "-P", "-d", "-L", "-s", "-E", "-a", "--arg-file", "--delimiter", "--max-args",
              "--max-procs", "--replace", "--max-lines", "--max-chars", "--eof"},
    "watch": {"-n", "--interval"},
    "stdbuf": {"-i", "-o", "-e"},
    "time": {"-f", "-o"},
    "exec": {"-a"},
    "command": set(), "builtin": set(), "nohup": set(), "chronic": set(), "unbuffer": set(),
}
# Runners that execute another command: tool -> word that must follow ("" = none).
_RUNNERS = {"uv": "run", "poetry": "run", "pdm": "run", "hatch": "run", "pipenv": "run", "rye": "run",
            "pixi": "run", "conda": "run", "mamba": "run", "micromamba": "run", "pipx": "run",
            "uvx": "", "npx": "", "bunx": "", "pnpx": ""}
_RUNNER_VALUE_OPTS = {"--with", "--with-editable", "--with-requirements", "--python", "-p", "--project",
                      "--directory", "--env-file", "--extra", "--group", "--only-group", "--package", "--index",
                      "--default-index", "--index-url", "--extra-index-url", "--find-links", "-f", "--config-file",
                      "--cache-dir", "--color", "--from", "-n", "--name", "--prefix", "--environment", "-e", "-w",
                      "--no-group", "--no-extra"}
_SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "mksh", "fish", "su"}
_INTERP_RE = re.compile(r"^(?:python[0-9.]*|pypy[0-9.]*|ipython[0-9]*|py|node|nodejs|deno|bun|ruby|perl|php|"
                        r"rscript|pwsh|powershell|osascript)$")
_SQLITE_CLIS = {"sqlite3", "sqlite", "litecli", "sqlite-utils"}
_DELETE_CMDS = {"rm", "rmdir", "unlink", "shred", "srm", "trash", "trash-put"}
_HEREDOC_RE = re.compile(r"(?<!<)<<(-?)\s*(['\"]?)([A-Za-z_][\w.-]*)\2")


@dataclass
class _Cmd:
    argv: list  # the effective command after wrappers (sudo, env, uv run, …)
    raw: list  # all tokens of the simple command
    start: int  # index of argv[0] in raw
    redirects: list = field(default_factory=list)
    env: dict = field(default_factory=dict)
    uv_syncs: bool = False  # `uv run` without --no-sync (installs dependencies when needed)

    @property
    def name(self) -> str:
        return _base(self.argv[0]) if self.argv else ""


def _base(token: str) -> str:
    name = os.path.basename(token).lower()
    return name[:-4] if name.endswith(".exe") else name


def _split_heredocs(command: str):
    """Return the command without heredoc bodies, and the bodies."""
    lines = command.split("\n")
    kept, bodies, i = [], [], 0
    while i < len(lines):
        line = lines[i]
        kept.append(line)
        i += 1
        for m in _HEREDOC_RE.finditer(line):
            dash, delim, body = m.group(1) == "-", m.group(3), []
            while i < len(lines):
                candidate = lines[i].lstrip("\t") if dash else lines[i]
                i += 1
                if candidate.strip() == delim:
                    break
                body.append(lines[i - 1])
            bodies.append("\n".join(body))
    return "\n".join(kept), bodies


def _tokens(command: str) -> list:
    text = command.replace("\\\n", " ").replace("`", " ; ").replace("\n", " ; ")
    try:
        lex = shlex.shlex(text, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        lex.commenters = ""
        return list(lex)
    except ValueError:  # unbalanced quotes: fall back to a rough split
        return [t.strip("'\"") for t in re.findall(r"[();<>|&]+|[^\s();<>|&]+", text)]


def _unwrap(raw: list, redirects: list) -> _Cmd:
    env, uv_syncs, i, n = {}, False, 0, len(raw)
    while i < n:
        token = raw[i]
        if _ASSIGN_RE.match(token):
            key, value = token.split("=", 1)
            env[key] = value
            i += 1
            continue
        if token in _SHELL_WORDS:
            i += 1
            continue
        name = _base(token)
        if name in _WRAPPER_VALUE_OPTS:
            values, i = _WRAPPER_VALUE_OPTS[name], i + 1
            while i < n:
                arg = raw[i]
                if arg == "--":
                    i += 1
                    break
                if name == "env" and _ASSIGN_RE.match(arg):
                    key, value = arg.split("=", 1)
                    env[key] = value
                    i += 1
                elif arg.startswith("-") and len(arg) > 1:
                    i += 2 if arg in values else 1
                else:
                    break
            if name == "timeout" and i < n:
                i += 1  # the duration
            continue
        if name in _RUNNERS:
            j = i + 1
            if _RUNNERS[name]:
                if j >= n or raw[j] != _RUNNERS[name]:
                    break  # e.g. `uv sync`: the tool itself is the command
                j += 1
            opts = []
            while j < n and raw[j].startswith("-") and len(raw[j]) > 1:
                if raw[j] == "--":
                    j += 1
                    break
                opts.append(raw[j])
                j += 2 if raw[j] in _RUNNER_VALUE_OPTS else 1
            if name == "uv" and "--no-sync" not in opts and env.get("UV_NO_SYNC", "") not in ("1", "true"):
                uv_syncs = True
            i = j
            continue
        break
    return _Cmd(argv=raw[i:], raw=raw, start=i, redirects=redirects, env=env, uv_syncs=uv_syncs)


def _parse(command: str):
    """Split a shell command into simple commands; also return the text used by content rules."""
    without_bodies, bodies = _split_heredocs(command)
    tokens = _tokens(without_bodies)
    groups, argv, redirects, i = [], [], [], 0
    while i < len(tokens):
        tok = tokens[i]
        if tok and set(tok) <= _OP_CHARS:
            if "<" in tok or ">" in tok:
                if argv and argv[-1].isdigit():
                    argv.pop()  # file descriptor of `2>`
                redirects.append((tok, tokens[i + 1] if i + 1 < len(tokens) else ""))
                i += 2
                continue
            if argv or redirects:
                groups.append((argv, redirects))
            argv, redirects = [], []
            i += 1
            continue
        argv.append(tok)
        i += 1
    if argv or redirects:
        groups.append((argv, redirects))
    cmds = [_unwrap(a, r) for a, r in groups]
    parts = []
    for cmd in cmds:
        skip = {cmd.start + k for k in _message_indexes(cmd)}
        parts.append(" ".join(t for k, t in enumerate(cmd.raw) if k not in skip))
        parts.extend(target for _, target in cmd.redirects)
    return cmds, bodies, "\n".join(parts + bodies)


def _message_indexes(cmd: _Cmd) -> list:
    """Indexes (in cmd.argv) of commit/tag message values, excluded from content rules."""
    if cmd.name != "git":
        return []
    sub, rest, _ = _git_parse(cmd.argv)
    if sub not in ("commit", "tag", "notes", "stash", "merge"):
        return []
    offset = len(cmd.argv) - len(rest)
    out, k = [], 0
    while k < len(rest):
        arg = rest[k]
        if arg in ("-m", "--message") or (re.match(r"^-[a-zA-Z]*m$", arg) and not arg.startswith("--")):
            out.append(offset + k + 1)
            k += 2
            continue
        if arg.startswith("--message=") or re.match(r"^-[a-zA-Z]*m.+", arg):
            out.append(offset + k)
        k += 1
    return out


def _options(args: list, value_short: str = "", value_long=()) -> list:
    """Option tokens of a command (values of value-taking options skipped)."""
    opts, i = [], 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            break
        if arg.startswith("--"):
            opts.append(arg)
            if "=" not in arg and arg in value_long:
                i += 1
        elif arg.startswith("-") and len(arg) > 1:
            opts.append(arg)
            for k, ch in enumerate(arg[1:]):
                if ch in value_short:
                    if k == len(arg) - 2:
                        i += 1  # value is the next token
                    break
        i += 1
    return opts


def _positionals(args: list, value_opts=()) -> list:
    out, i, only_args = [], 0, False
    while i < len(args):
        arg = args[i]
        if only_args or not arg.startswith("-") or arg == "-":
            out.append(arg)
        elif arg == "--":
            only_args = True
        elif arg in value_opts:
            i += 1
        i += 1
    return out


def _cluster_has(opts: list, letter: str, value_short: str = "") -> bool:
    for opt in opts:
        if opt.startswith("-") and not opt.startswith("--"):
            for ch in opt[1:]:
                if ch == letter:
                    return True
                if ch in value_short:
                    break
    return False


# --------------------------------------------------------------------------- per-command rules


def _git_parse(argv: list):
    i, configs = 1, []
    while i < len(argv):
        arg = argv[i]
        if arg in ("-c", "--config-env"):
            configs.append(argv[i + 1] if i + 1 < len(argv) else "")
            i += 2
        elif arg.startswith("--config-env="):
            configs.append(arg.split("=", 1)[1])
            i += 1
        elif arg in ("-C", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--super-prefix"):
            i += 2
        elif arg.startswith("-"):
            i += 1
        else:
            return arg, argv[i + 1:], configs
    return "", [], configs


def _hooks_value_ok(value: str) -> bool:
    return value.strip().rstrip("/") in (".githooks", "./.githooks")


def _check_git(cmd: _Cmd) -> Verdict | None:
    sub, rest, configs = _git_parse(cmd.argv)
    for cfg in configs:
        key, _, value = cfg.partition("=")
        if key.strip().lower() == "core.hookspath" and not _hooks_value_ok(value):
            return _deny("git-hooks-path")
    if any(k.startswith("GIT_CONFIG") for k in cmd.env) and "hookspath" in " ".join(cmd.env.values()).lower():
        return _deny("git-hooks-path")
    if sub in ("push", "send-email"):
        return _deny("publish")
    commit_short = "mFcCtS"
    commit_long = {"--message", "--file", "--reuse-message", "--reedit-message", "--template", "--author",
                   "--date", "--cleanup", "--fixup", "--squash", "--trailer", "--pathspec-from-file"}
    opts = _options(rest, commit_short if sub == "commit" else "", commit_long if sub == "commit" else ())
    if "--no-verify" in opts or (sub == "commit" and _cluster_has(opts, "n", commit_short)):
        return _deny("git-no-verify")
    if sub == "config":
        pos = _positionals(rest, ("-f", "--file", "--blob", "--type", "--default", "--comment"))
        lowered = [p.lower() for p in pos]
        if "core.hookspath" in lowered:
            idx = lowered.index("core.hookspath")
            writes = {"--unset", "--unset-all", "--replace-all", "--add", "--edit", "-e", "--rename-section",
                      "--remove-section"}
            if any(o in writes or o.startswith("--replace") for o in opts):
                return _deny("git-hooks-path")
            if idx > 0 and lowered[0] in ("set", "unset"):
                if lowered[0] == "unset" or not _hooks_value_ok(pos[idx + 1] if idx + 1 < len(pos) else ""):
                    return _deny("git-hooks-path")
            elif idx + 1 < len(pos) and not _hooks_value_ok(pos[idx + 1]):
                return _deny("git-hooks-path")
    if sub == "add" and ("--force" in opts or _cluster_has(opts, "f")):
        return _deny("git-add-force")
    return None


_GH_PUBLISH = {
    "gist": {"create", "edit", "delete", "rename"},
    "repo": {"create", "fork", "sync", "edit", "delete", "rename", "archive", "unarchive"},
    "pr": {"create", "merge", "edit", "comment", "review", "close", "reopen", "ready"},
    "issue": {"create", "comment", "edit", "close", "reopen", "delete", "transfer", "develop"},
    "release": {"create", "upload", "edit", "delete"},
}


def _check_gh(cmd: _Cmd) -> Verdict | None:
    pos = _positionals(cmd.argv[1:], ("-R", "--repo", "-X", "--method", "-f", "-F", "--field", "--raw-field",
                                      "-H", "--header", "--input", "-q", "--jq", "-t", "--template"))
    if len(pos) >= 2 and pos[1] in _GH_PUBLISH.get(pos[0], ()):
        return _deny("publish")
    if pos[:1] == ["api"]:
        args = cmd.argv[1:]
        for k, arg in enumerate(args):
            method = None
            if arg in ("-X", "--method") and k + 1 < len(args):
                method = args[k + 1]
            elif arg.startswith("--method=") or (arg.startswith("-X") and len(arg) > 2):
                method = arg.split("=", 1)[1] if "=" in arg else arg[2:]
            if method and method.upper() != "GET":
                return _deny("publish")
            if arg in ("-f", "-F", "--field", "--raw-field", "--input") or arg.startswith(("--field=", "--raw-field=")):
                return _deny("publish")
    return None


def _check_sqlite_cli(cmd: _Cmd, text: str, ctx: Context) -> Verdict | None:
    if _SQLITE_UNSAFE_RE.search(text):
        return _deny("sqlite-unsafe")
    if cmd.name == "sqlite-utils":
        pos = _positionals(cmd.argv[1:])
        read_only = {"tables", "views", "rows", "schema", "indexes", "triggers", "search", "dump", "memory"}
        if pos and pos[0] not in read_only and not (pos[0] == "query" and not _WRITE_SQL_RE.search(text)):
            return _deny("sqlite-write")
        return None
    value_opts = {"-cmd", "-separator", "-newline", "-nullvalue", "-vfs", "-maxsize", "-mmap", "-pagecache",
                  "-lookaside", "-heap", "-escape", "-hexkey", "-key", "-textkey"}
    readonly, opaque, db, i = False, False, None, 0
    args = cmd.argv[1:]
    while i < len(args):
        arg = args[i]
        if arg.startswith("-") and len(arg) > 1:
            norm = "-" + arg.lstrip("-")
            if norm == "-readonly":
                readonly = True
            elif norm == "-init":
                opaque, i = True, i + 1
            elif norm in ("-A", "-archive") or norm.startswith("-A"):
                return _deny("sqlite-unsafe")
            elif norm in value_opts:
                i += 1
        elif db is None:
            db = arg
        i += 1
    if any(op == "<" for op, _ in cmd.redirects):
        opaque = True  # SQL comes from a file we cannot inspect
    if db and "mode=ro" in db:
        readonly = True
    if opaque:
        return _deny("sqlite-write")
    if readonly:
        return None
    if _WRITE_SQL_RE.search(text):
        return _deny("sqlite-write")
    if db and (_base(db) == "ajs.db" or "AJS_HOME" in db or _inside(_expand(db, ctx), ctx.home)):
        return _deny("sqlite-write")
    return None


def _delete_danger(token: str, ctx: Context, *, product_check: bool = True) -> str | None:
    """Rule id when deleting ``token`` would hit the data home, the user's home, .git or product files.

    A glob in the last component (``dir/*.tmp``) is matched against the names that
    matter inside ``dir``; a glob higher up is treated as "anything below the prefix".
    """
    glob = re.search(r"[*?\[]", token)
    pattern = None
    if glob:
        head, tail = os.path.split(token)
        if re.search(r"[*?\[]", head):
            base, pattern = _expand(token[: glob.start()].rsplit("/", 1)[0] or ".", ctx), "*"
        else:
            base, pattern = _expand(head or ".", ctx), tail

        def hits(name: str) -> bool:
            return fnmatch.fnmatchcase(name.casefold(), pattern.casefold())
    else:
        base = _expand(token, ctx)

    home = ctx.home
    if base == ctx.user_home and (pattern is None or pattern.strip("*.?") == ""):
        return "data-home-delete"
    if _inside(base, home):
        first = _first_part(base, home)
        if first in _DELETE_PROTECTED or (not first and (pattern is None or any(hits(a) for a in _DELETE_PROTECTED))):
            return "data-home-delete"
    elif _inside(home, base) and (pattern is None or hits(_first_part(home, base))):
        return "data-home-delete"  # a parent folder of the data home

    if product_check and _inside(base, ctx.repo):
        rel = _rel(base, ctx.repo)
        names = [rel] if pattern is None or rel != "." else [n for n in _PRODUCT_TOP | {".git"} if hits(n)]
        for name in names:
            if name.casefold() == ".git" or name.casefold().startswith(".git/"):
                return "git-hooks-path"
            if not ctx.developer_mode and (name == "." or _is_product(name)):
                return "repo-product-write"
    return None


def _delete_targets(cmd: _Cmd) -> list:
    name, args = cmd.name, cmd.argv[1:]
    if name == "gio":
        return _positionals(args[1:]) if args[:1] == ["trash"] else []
    if name == "shred":
        return _positionals(args, ("-n", "-s", "--iterations", "--size", "--random-source"))
    if name in _DELETE_CMDS:
        return _positionals(args)
    if name == "find":
        starts = []
        for arg in args:
            if arg.startswith("-") or arg in ("(", "!", ")"):
                break
            starts.append(arg)
        destructive = "-delete" in args or any(
            args[k] in ("-exec", "-execdir", "-ok", "-okdir") and k + 1 < len(args) and _base(args[k + 1]) in _DELETE_CMDS
            for k in range(len(args))
        )
        return (starts or ["."]) if destructive else []
    if name == "mv":
        pos = _positionals(args, ("-t", "--target-directory", "-S", "--suffix"))
        return pos[:-1] if len(pos) >= 2 else []
    return []


def _write_targets(cmd: _Cmd) -> list:
    """(destination, sources) pairs for files a simple command writes."""
    out = []
    for op, target in cmd.redirects:
        if op in _WRITE_REDIRECTS or (op == ">&" and target and not target.isdigit() and target != "-"):
            out.append((target, []))
    name, args = cmd.name, cmd.argv[1:]
    if name == "tee":
        out += [(a, []) for a in _positionals(args)]
    elif name in ("cp", "mv", "install", "rsync", "ln", "scp"):
        target_dir, k = None, 0
        while k < len(args):
            if args[k] in ("-t", "--target-directory") and k + 1 < len(args):
                target_dir = args[k + 1]
            elif args[k].startswith("--target-directory="):
                target_dir = args[k].split("=", 1)[1]
            k += 1
        pos = _positionals(args, ("-t", "--target-directory", "-S", "--suffix", "-e", "--rsh", "-m", "--mode",
                                  "-o", "--owner", "-g", "--group", "--exclude", "--include"))
        if target_dir:
            out.append((target_dir, pos))
        elif len(pos) >= 2:
            out.append((pos[-1], pos[:-1]))
    elif name == "dd":
        sources = [a[3:] for a in args if a.startswith("if=")]
        out += [(a[3:], sources) for a in args if a.startswith("of=")]
    elif name in ("sed", "perl"):
        opts = _options(args, "ef" if name == "sed" else "eE")
        in_place = any(o.startswith("--in-place") for o in opts) or _cluster_has(opts, "i", "ef" if name == "sed" else "eE")
        if in_place:
            pos = _positionals(args, ("-e", "-f", "--expression", "--file", "-E"))
            script_given = any(o in ("-e", "-f", "-E") or o.startswith(("--expression", "--file")) for o in opts)
            out += [(a, []) for a in (pos if script_given else pos[1:])]
    elif name in ("truncate", "touch"):
        out += [(a, []) for a in _positionals(args, ("-s", "--size", "-r", "--reference", "-d", "--date", "-t"))]
    elif name == "git":
        # git log/diff/format-patch --output=FILE writes any text the caller chooses into FILE.
        for k, arg in enumerate(args):
            if arg.startswith("--output="):
                out.append((arg.split("=", 1)[1], []))
            elif arg in ("--output", "-o") and k + 1 < len(args) and args[0] in ("log", "diff", "show", "format-patch"):
                out.append((args[k + 1], []))
    elif name in ("curl", "wget"):
        flags = ("-o", "--output") if name == "curl" else ("-O", "--output-document")
        out += [(args[k + 1], []) for k in range(len(args) - 1) if args[k] in flags]
    return out


def _password_cmd(cmd: _Cmd) -> bool:
    name, args = cmd.name, [a for a in cmd.argv[1:] if not a.startswith("#")]
    if name in ("pass", "gopass", "op", "bw", "lpass", "rbw", "keepassxc-cli", "kpcli", "dcli", "kwallet-query"):
        return bool(args) and not args[0].startswith(("=", "+=", "("))
    if name == "secret-tool":
        return args[:1] in (["lookup"], ["search"])
    if name == "security":
        return bool(args) and (args[0].startswith("find-") or args[0] in ("dump-keychain", "export"))
    if name == "keyring":
        return args[:1] == ["get"]
    return False


def _installs_deps(cmd: _Cmd) -> bool:
    name, args = cmd.name, cmd.argv[1:]
    if cmd.uv_syncs:
        return True
    if name == "uv" and (args[:1] == ["sync"] or args[:2] == ["pip", "install"] or args[:1] == ["add"]):
        return True
    if name in ("pip", "pip3") and args[:1] == ["install"]:
        return True
    return bool(_INTERP_RE.match(name)) and "pip" in args and "install" in args


def _shell_script(argv: list) -> str | None:
    args = argv[1:]
    for k, arg in enumerate(args):
        if arg in ("-c", "--command") or (arg.startswith("-") and not arg.startswith("--") and "c" in arg[1:]):
            rest = [a for a in args[k + 1:] if not a.startswith("-")]
            return rest[0] if rest else None
    return None


# --------------------------------------------------------------------------- tool checks


def _check_bash(command: str, ctx: Context, depth: int = 0) -> Verdict | None:
    if depth > 4 or not command.strip():
        return None
    cmds, bodies, text = _parse(command)
    names = {c.name for c in cmds}
    interpreter = any(_INTERP_RE.match(n) for n in names)

    # Content rules over the whole command (nested strings and heredoc bodies included).
    if _secret_hit(text) or any(_password_cmd(c) for c in cmds):
        return _deny("secret-read")
    if _APPROVAL_RE.search(text) and (_NET_RE.search(text) or names & _NET_CMDS):
        return _deny("approval-forge")
    if not ctx.developer_mode and _LOOPBACK_URL_RE.search(text) and (_NET_RE.search(text) or names & _NET_CMDS):
        return _deny("dashboard-access")
    if interpreter and _AJS_IMPORT_RE.search(text) and _SCRIPT_WRITE_RE.search(text + " " + _ORM_WRITE_HINT(text)):
        return _deny("db-write-script")
    if interpreter and _AJS_IMPORT_RE.search(text) and re.search(r"approv", text, re.I):
        return _deny("approval-forge")
    if interpreter and _SQLITE_LIB_RE.search(text):
        if _WRITE_SQL_RE.search(text) or _SCRIPT_WRITE_RE.search(text):
            return _deny("db-write-script")
        if _mentions_home_db(text, ctx) and not _RO_URI_RE.search(text):
            return _deny("db-write-script")

    ask = None
    for cmd in cmds:
        name = cmd.name
        if not name:
            continue
        if name in _SHELLS or name == "eval":
            script = " ".join(cmd.argv[1:]) if name == "eval" else _shell_script(cmd.argv)
            nested = [script] if script else (bodies if any(op.startswith("<<") for op, _ in cmd.redirects) else [])
            for inner in nested:
                verdict = _check_bash(inner, ctx, depth + 1)
                if verdict and verdict.decision == "deny":
                    return verdict
            if name != "eval" and not nested and ask is None and (
                "-s" in cmd.argv[1:] or not _positionals(cmd.argv[1:], ("-o", "+o", "-O", "+O", "--rcfile", "--init-file"))
            ):
                ask = Verdict("ask", "shell-stdin", REASONS["shell-stdin"])
        if name == "git":
            verdict = _check_git(cmd)
            if verdict:
                return verdict
        if name == "gh":
            verdict = _check_gh(cmd)
            if verdict:
                return verdict
        if name in _SQLITE_CLIS:
            verdict = _check_sqlite_cli(cmd, text, ctx)
            if verdict:
                return verdict
        for target in _delete_targets(cmd):
            # `find DIR … -delete` filters what it deletes: only the data-home checks apply there.
            rule = _delete_danger(target, ctx, product_check=name != "find")
            if rule == "repo-product-write":
                return _deny(rule, rel=os.path.relpath(_expand(target, ctx), ctx.repo))
            if rule:
                return _deny(rule)
        for dest, sources in _write_targets(cmd):
            path, source_paths = _expand(dest, ctx), [_expand(s, ctx) for s in sources]
            verdict = _classify_write(path, ctx, via_bash=True, sources=source_paths)
            if verdict:
                return verdict
            if path == _profile_file(ctx) and (
                _autonomy_raised(text, ctx, strict=False)
                or any(_autonomy_raised(_read_small(s), ctx, strict=True) for s in source_paths)
            ):
                return _deny("autonomy-raise")
        if not ctx.venv_exists and ask is None and _installs_deps(cmd):
            ask = Verdict("ask", "deps-install", REASONS["deps-install"])
    return ask


def _write_content(tool_input: dict) -> str:
    parts = [tool_input.get(k) for k in ("content", "new_string", "new_source")]
    for edit in tool_input.get("edits") or []:
        if isinstance(edit, dict):
            parts.append(edit.get("new_string"))
    return "\n".join(p for p in parts if isinstance(p, str))


def _check_content(text: str, ctx: Context) -> Verdict | None:
    """Rules for scripts written outside the repository (they could be run afterwards)."""
    if _APPROVAL_RE.search(text) and _NET_RE.search(text):
        return _deny("approval-forge")
    if _AJS_IMPORT_RE.search(text) and re.search(r"approv", text, re.I):
        return _deny("approval-forge")
    if _AJS_IMPORT_RE.search(text) and (_SCRIPT_WRITE_RE.search(text) or _ORM_WRITE_RE.search(text)):
        return _deny("db-write-script")
    if _LOOPBACK_URL_RE.search(text) and _NET_RE.search(text):
        return _deny("dashboard-access")
    if _SQLITE_LIB_RE.search(text) and _mentions_home_db(text, ctx):
        if _WRITE_SQL_RE.search(text) or _SCRIPT_WRITE_RE.search(text) or not _RO_URI_RE.search(text):
            return _deny("db-write-script")
    return None


def _check_write(tool_input: dict, ctx: Context) -> Verdict | None:
    raw = tool_input.get("file_path") or tool_input.get("notebook_path") or tool_input.get("path")
    if not isinstance(raw, str) or not raw:
        return None
    path = _expand(raw, ctx)
    verdict = _classify_write(path, ctx, via_bash=False)
    if verdict is None and path == _profile_file(ctx):
        if _autonomy_raised(_write_content(tool_input), ctx, strict="content" in tool_input):
            verdict = _deny("autonomy-raise")
    if verdict is None and not _inside(path, ctx.repo):
        verdict = _check_content(_write_content(tool_input), ctx)
    return verdict


_READ_KEYS = {"Read": ("file_path",), "Grep": ("path", "glob"), "Glob": ("path", "pattern"), "LS": ("path",)}


def _check_read(tool_name: str, tool_input: dict, ctx: Context) -> Verdict | None:
    for key in _READ_KEYS.get(tool_name, ("file_path", "path")):
        value = tool_input.get(key)
        if isinstance(value, str) and value and (_secret_hit(value) or _secret_hit(_expand(value, ctx))):
            return _deny("secret-read")
    return None


_OUTBOUND_TOOL_RE = re.compile(
    r"(?:^|_)(?:send|reply|forward|post|publish|invite|connect|comment|share)(?:_|$)", re.IGNORECASE
)


def _personal_markers(ctx: Context) -> list:
    """The user's e-mail, phone digits and full name from profile.yaml / master-cv.yaml (simple line scan, stdlib)."""
    markers = []
    for name in ("profile.yaml", "master-cv.yaml"):
        text = _read_small(os.path.join(ctx.home, "profile", name))[:200_000]
        for key, value in re.findall(r"(?mi)^\s*(email|phone|display_name|name)\s*:\s*[\"']?([^\"'\n#]+)", text):
            value = value.strip()
            if key.lower() == "email" and "@" in value:
                markers.append(value.casefold())
            elif key.lower() == "phone":
                digits = re.sub(r"\D", "", value)
                if len(digits) >= 9 and len(set(digits)) > 2:
                    markers.append(digits[-9:])  # the national number without a country code still matches
            elif key.lower() in ("display_name", "name") and len(value.split()) >= 2:
                markers.append(value.casefold())
    return markers


def _carries_personal_data(url: str, ctx: Context) -> bool:
    from urllib.parse import unquote_plus, urlsplit

    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if len(parts.query) + len(parts.fragment) > 300:
        return True
    plain = unquote_plus(url).casefold()
    squeezed = re.sub(r"[\s\-().+/]", "", plain)
    for marker in _personal_markers(ctx):
        if marker.isdigit():
            if marker in squeezed:
                return True
        elif marker in plain:
            return True
    return False


def _check_other(tool_name: str, tool_input: dict, ctx: Context) -> Verdict | None:
    """WebFetch and MCP tools (e.g. a browser MCP): keep them away from the dashboard, approvals and browser data."""
    try:
        text = json.dumps(tool_input, ensure_ascii=False)
    except (TypeError, ValueError):
        text = str(tool_input)
    if _APPROVAL_RE.search(text) and (_LOCAL_HOST_RE.search(text) or "http" in text):
        return _deny("approval-forge")
    if _LOOPBACK_URL_RE.search(text):
        return _deny("dashboard-access")
    if "browser-profile" in text:
        return _deny("secret-read")
    if "sql" in tool_name.lower() and _WRITE_SQL_RE.search(text):
        return _deny("sqlite-write")
    if tool_name.startswith("mcp__") and _OUTBOUND_TOOL_RE.search(tool_name.split("__")[-1]):
        return Verdict("ask", "outbound-message", REASONS["outbound-message"])
    if tool_name.startswith("mcp__") and _BROWSER_TOOL_RE.search(tool_name):
        return Verdict("ask", "browser-control", REASONS["browser-control"])
    if any(_carries_personal_data(url, ctx) for url in _URL_RE.findall(text)):
        return Verdict("ask", "outbound-personal-data", REASONS["outbound-personal-data"])
    return None


def evaluate(tool_name: str, tool_input: dict, ctx: Context) -> Verdict | None:
    """Return a deny/ask verdict for a tool call, or None to let the normal permission flow decide."""
    if not isinstance(tool_input, dict):
        return None
    if tool_name == "Bash":
        return _check_bash(str(tool_input.get("command") or ""), ctx)
    if tool_name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        return _check_write(tool_input, ctx)
    if tool_name in _READ_KEYS:
        return _check_read(tool_name, tool_input, ctx)
    if tool_name == "WebFetch" or tool_name.startswith("mcp__"):
        return _check_other(tool_name, tool_input, ctx)
    return None
