"""Structural guarantees of the approval gate (N1, R34, R36, R41).

* Only the dashboard route handler ``POST /approvals/{id}/approve`` creates an approval:
  no other code in the package constructs an ``Approval`` row, inserts into
  ``approvals`` or makes a used/withdrawn approval usable again.
* No CLI command and no API route can reach that code.
* The click that sends a form is private to the guarded submit path; there is no
  ``confirmed=True`` style switch; the browser module never presses Escape and never
  opens extra tabs.
"""

from __future__ import annotations

import argparse
import ast
import inspect
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[2] / "ajs"
APPROVAL_WRITER = ("web/approvals.py", "_create_approval")
CONSTRUCTORS = {"model_validate", "model_construct", "parse_obj", "construct", "validate", "from_orm", "model_validate_json"}


def _modules():
    for path in sorted(PKG.rglob("*.py")):
        yield path.relative_to(PKG).as_posix(), ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _enclosing_functions(tree):
    """node -> name of the innermost enclosing function."""
    owners = {}

    def walk(node, owner):
        for child in ast.iter_child_nodes(node):
            name = child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else owner
            owners[child] = name
            walk(child, name)

    walk(tree, None)
    return owners


def _is_approval(node):
    return (isinstance(node, ast.Name) and node.id == "Approval") or (isinstance(node, ast.Attribute) and node.attr == "Approval")


def test_only_the_dashboard_handler_writes_approval_rows():
    writers = []
    for rel, tree in _modules():
        owners = _enclosing_functions(tree)
        for node in ast.walk(tree):
            where = (rel, owners.get(node))
            if isinstance(node, ast.Call):
                func = node.func
                if _is_approval(func):
                    writers.append(("Approval(...)", *where))
                if isinstance(func, ast.Attribute) and func.attr in CONSTRUCTORS and _is_approval(func.value):
                    writers.append((f"Approval.{func.attr}", *where))
                if isinstance(func, ast.Name) and func.id == "insert" and node.args and _is_approval(node.args[0]):
                    writers.append(("insert(Approval)", *where))
                for kw in node.keywords:  # .values(consumed_at=None) would make a used approval usable again
                    if kw.arg in ("consumed_at", "revoked_at") and isinstance(kw.value, ast.Constant) and kw.value.value is None:
                        writers.append((f"{kw.arg}=None", *where))
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if (isinstance(target, ast.Attribute) and target.attr in ("consumed_at", "revoked_at", "approved_via")
                            and isinstance(node.value, ast.Constant) and node.value.value in (None, "dashboard")):
                        writers.append((f".{target.attr} = {node.value.value!r}", *where))
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                text = " ".join(node.value.lower().split())
                if "insert into approvals" in text or "update approvals" in text:
                    writers.append(("raw SQL on approvals", *where))
    assert {(rel, fn) for _, rel, fn in writers} == {APPROVAL_WRITER}, writers


def test_the_approval_writer_is_called_only_by_the_approve_route():
    callers = []
    for rel, tree in _modules():
        owners = _enclosing_functions(tree)
        for node in ast.walk(tree):
            ref = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None
            if ref == "_create_approval":
                callers.append((rel, owners.get(node)))
            if isinstance(node, ast.Constant) and node.value == "_create_approval":
                callers.append((rel, "string reference"))
    assert callers == [("web/approvals.py", "approve")], callers


def test_no_cli_or_api_module_imports_the_dashboard_approval_module():
    offenders = []
    for rel, tree in _modules():
        if rel == "main.py" or rel.startswith("web/"):
            continue  # main.py mounts the dashboard router; the web package is the dashboard
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.ImportFrom):
                names = [f"{node.module}.{a.name}" if node.module else a.name for a in node.names] + [node.module or ""]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            if any("web.approvals" in n or n.endswith("_create_approval") for n in names):
                offenders.append(rel)
    assert offenders == []


def _flatten(routes, prefix=""):
    for route in routes:
        if type(route).__name__ == "_IncludedRouter":
            context = getattr(route, "include_context", None)
            yield from _flatten(route.original_router.routes, prefix + (getattr(context, "prefix", "") or ""))
        elif hasattr(route, "endpoint"):
            yield prefix + route.path, set(getattr(route, "methods", None) or ()), route.endpoint


def test_routes_only_the_approve_handler_can_create_an_approval(client):
    routes = list(_flatten(client.app.routes))
    assert len(routes) > 30  # the walk reached the included routers
    creating = []
    for path, methods, endpoint in routes:
        source = inspect.getsource(endpoint)
        if "_create_approval" in source or "Approval(" in source:
            creating.append((path, methods))
        if path.startswith("/api"):
            assert "approv" not in path and "package" not in path and "submission" not in path, path
    assert creating == [("/approvals/{package_id}/approve", {"POST"})]
    assert not any("approv" in p for p in client.app.openapi()["paths"])
    for method, path in (("post", "/api/approvals"), ("post", "/api/packages/1/approve"), ("put", "/api/approvals/1")):
        assert getattr(client, method)(path, json={}).status_code in (404, 405), path


def _leaf_commands(parser, trail=()):
    for action in parser._actions:  # noqa: SLF001
        if isinstance(action, argparse._SubParsersAction):  # noqa: SLF001
            for name, child in action.choices.items():
                yield from _leaf_commands(child, (*trail, name))
    func = parser.get_default("func")
    if func is not None:
        yield trail, func


def test_no_cli_command_can_create_an_approval():
    from ajs.cli import build_parser

    commands = list(_leaf_commands(build_parser()))
    assert len(commands) > 20
    names = {" ".join(trail) for trail, _ in commands}
    assert {"apply prepare", "apply status", "apply inspect", "apply fill", "apply submit", "apply mark-sent"} <= names
    for trail, func in commands:
        assert "approv" not in trail[-1], trail
        module = inspect.getmodule(func)
        assert module is not None and not module.__name__.startswith("ajs.web"), trail
        source = inspect.getsource(func)
        assert "_create_approval" not in source and "Approval(" not in source, trail


def _automation_trees():
    for rel, tree in _modules():
        if rel.startswith("automation/") or rel == "cli/apply.py":
            yield rel, tree


def test_final_click_is_private_to_the_guarded_submit():
    calls = []
    for rel, tree in _modules():
        owners = _enclosing_functions(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None
                if name == "_guarded_click":
                    calls.append((rel, owners.get(node)))
    assert calls and set(calls) == {("automation/submit.py", "guarded_submit")}, calls


def test_no_confirmation_switch_no_escape_no_extra_tabs():
    allowed_clicks = {"_guarded_click", "reject_cookies", "choose_custom", "choose_radio"}
    for rel, tree in _automation_trees():
        owners = _enclosing_functions(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                for kw in node.keywords:
                    assert not (kw.arg and "confirm" in kw.arg and isinstance(kw.value, ast.Constant) and kw.value.value is True), rel
                func = node.func
                if isinstance(func, ast.Attribute):
                    assert func.attr not in ("new_page", "bring_to_front", "dispatch_event"), (rel, func.attr)
                    if func.attr in ("click", "dblclick", "tap", "submit", "request_submit"):
                        assert owners.get(node) in allowed_clicks, (rel, owners.get(node), func.attr)
                    if func.attr in ("press", "type", "keyboard"):
                        assert not any(isinstance(a, ast.Constant) and "Escape" in str(a.value) for a in node.args), rel
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                params = [a.arg for a in node.args.args + node.args.kwonlyargs]
                assert not any("confirm" in p for p in params), (rel, node.name)
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and owners.get(node) is not None:
                code = node.value
                assert "Escape" not in code or "Escape closes" in code or "WITHOUT Escape" in code, (rel, owners.get(node))
                if ".click()" in code or ".submit()" in code or "requestSubmit" in code:
                    assert owners.get(node) in {"tick", "choose_radio"}, (rel, owners.get(node))


def test_inspect_and_fill_never_reach_a_forward_click():
    from ajs.automation import runner

    source = inspect.getsource(runner)
    assert "_guarded_click" not in source and "guarded_submit" not in source and ".click(" not in source
    assert "reject_cookies" not in inspect.getsource(runner.run_inspect)  # inspect clicks nothing at all


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:8765/approvals/1", "http://localhost:8765/", "http://[::1]:8765/decisions",
    "http://127.0.0.1:9000/approvals/2", "http://127.0.0.1:9000/settings/autonomy", "file:///etc/passwd",
    "javascript:alert(1)", "https://www.linkedin.com/jobs/view/123/", "https://de.xing.com/jobs/x-123",
])
def test_browser_refuses_the_dashboard(ahome, url):
    from ajs.automation.browser import NavigationRefused, check_navigation

    with pytest.raises(NavigationRefused):
        check_navigation(url, ahome)


def test_browser_allows_employer_pages(ahome):
    from ajs.automation.browser import check_navigation

    check_navigation("https://jobs.example.com/acme/apply", ahome)
    check_navigation("http://127.0.0.1:43123/simple.html", ahome)  # a local test form on another port
