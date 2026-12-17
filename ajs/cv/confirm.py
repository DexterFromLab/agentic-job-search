"""Mark master CV facts as confirmed by the candidate, changing nothing else in the file.

``master-cv.yaml`` is written by people and agents and may carry comments and a layout
worth keeping, so this module does not re-dump the YAML. It locates each fact's mapping
with the YAML composer and rewrites only its ``confirmed`` value (and, when given, its
``evidence``), or inserts those keys right below the ``id`` line of a block mapping.

Public API: ``confirm_facts``.
"""

from __future__ import annotations

import datetime as _dt
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .issues import ERROR
from .schema import MasterCVError, validate_master


@dataclass
class ConfirmResult:
    confirmed: list[str] = field(default_factory=list)
    already: list[str] = field(default_factory=list)
    backup: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"confirmed": self.confirmed, "already_confirmed": self.already, "backup": self.backup}


@dataclass
class _Edit:
    start: int
    end: int
    text: str


def _mappings(node: yaml.Node, parent_id: str | None = None):
    """Yield ``(mapping_node, own_id, parent_id)`` for every mapping that has an ``id`` key."""
    if isinstance(node, yaml.MappingNode):
        own = None
        for key, value in node.value:
            if isinstance(key, yaml.ScalarNode) and key.value == "id" and isinstance(value, yaml.ScalarNode):
                own = value.value
        if own is not None:
            yield node, own, parent_id
        for _key, value in node.value:
            yield from _mappings(value, own or parent_id)
    elif isinstance(node, yaml.SequenceNode):
        for item in node.value:
            yield from _mappings(item, parent_id)


def _pair(node: yaml.MappingNode, name: str) -> tuple[yaml.Node, yaml.Node] | None:
    for key, value in node.value:
        if isinstance(key, yaml.ScalarNode) and key.value == name:
            return key, value
    return None


def _scalar_text(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)  # a JSON string is a valid double-quoted YAML scalar


def _edits_for(text: str, node: yaml.MappingNode, fact_id: str, evidence: str | None) -> list[_Edit]:
    edits: list[_Edit] = []
    inserts: list[str] = []
    for name, new in (("confirmed", "true"), ("evidence", _scalar_text(evidence) if evidence else None)):
        if new is None:
            continue
        found = _pair(node, name)
        if found is not None:
            _key, value = found
            if not isinstance(value, yaml.ScalarNode):
                raise MasterCVError(f"{fact_id}: '{name}' is not a simple value; edit master-cv.yaml by hand")
            edits.append(_Edit(value.start_mark.index, value.end_mark.index, new))
        else:
            inserts.append(f"{name}: {new}")
    if inserts:
        if node.flow_style:
            # Inline {id: x, ...}: add the keys just before the closing brace.
            close = text.rfind("}", node.start_mark.index, node.end_mark.index)
            if close == -1:
                raise MasterCVError(f"{fact_id}: written in an unusual inline style; edit master-cv.yaml by hand")
            edits.append(_Edit(close, close, "".join(f", {line}" for line in inserts)))
            return edits
        id_key, id_value = _pair(node, "id")  # type: ignore[misc]
        line_end = text.find("\n", id_value.end_mark.index)
        line_end = len(text) if line_end == -1 else line_end
        indent = " " * id_key.start_mark.column
        edits.append(_Edit(line_end, line_end, "".join(f"\n{indent}{line}" for line in inserts)))
    return edits


def confirm_facts(
    path: str | Path,
    ids: list[str],
    *,
    evidence: str | None = None,
    children: bool = False,
    backups_dir: str | Path | None = None,
    all_unconfirmed: bool = False,
    exclude: list[str] | None = None,
) -> ConfirmResult:
    """Set ``confirmed: true`` on the given fact ids (and their bullets with ``children``).

    ``all_unconfirmed`` confirms every fact that is not confirmed yet, except the ids in
    ``exclude`` and their bullets: for a user who said their whole CV is true, with named
    exceptions. It needs ``evidence`` (the user's words).

    Unknown ids raise MasterCVError and nothing is written. The original file is copied to
    ``backups_dir`` first; if the result does not validate, the original is restored.
    """
    p = Path(path).expanduser()
    try:
        text = p.read_text(encoding="utf-8")
        root = yaml.compose(text, Loader=yaml.SafeLoader)
    except (OSError, yaml.YAMLError) as exc:
        raise MasterCVError(f"cannot read master CV {p}: {exc}") from exc
    if root is None:
        raise MasterCVError("the master CV is empty")

    wanted = [i.strip() for i in ids if i and i.strip()]
    skipped = [i.strip() for i in exclude or [] if i and i.strip()]
    nodes = list(_mappings(root))
    known = {fid for _n, fid, _p in nodes}
    unknown = [i for i in wanted + skipped if i not in known]
    if unknown:
        raise MasterCVError("unknown fact id(s): " + ", ".join(unknown) + " (see `ajs cv show`)")
    if all_unconfirmed:
        if wanted:
            raise MasterCVError("give either fact ids or --all, not both")
        if not (evidence or "").strip():
            raise MasterCVError('--all needs --evidence with the user\'s words, e.g. "the user said the whole CV is true, on 2026-01-15"')
        parent_of = {fid: parent for _n, fid, parent in nodes}

        def excluded(fid: str | None) -> bool:
            while fid is not None:
                if fid in skipped:
                    return True
                fid = parent_of.get(fid)
            return False

        def is_confirmed(node: yaml.MappingNode) -> bool:
            current = _pair(node, "confirmed")
            return current is not None and isinstance(current[1], yaml.ScalarNode) and current[1].value.lower() == "true"

        wanted = [fid for node, fid, _p in nodes if not is_confirmed(node) and not excluded(fid)]
        if not wanted:
            return ConfirmResult()
    elif not wanted:
        raise MasterCVError("give at least one fact id (see `ajs cv show --unconfirmed`), or --all")

    targets = set(wanted)
    if children:
        targets |= {fid for _n, fid, parent in nodes if parent in targets}

    result = ConfirmResult()
    edits: list[_Edit] = []
    for node, fid, _parent in nodes:
        if fid not in targets:
            continue
        current = _pair(node, "confirmed")
        is_true = current is not None and isinstance(current[1], yaml.ScalarNode) and current[1].value.lower() == "true"
        if is_true and not evidence:
            result.already.append(fid)
            continue
        edits.extend(_edits_for(text, node, fid, evidence))
        (result.already if is_true else result.confirmed).append(fid)

    if not edits:
        return result
    new_text = text
    for edit in sorted(edits, key=lambda e: e.start, reverse=True):
        new_text = new_text[: edit.start] + edit.text + new_text[edit.end :]

    def errors(raw: Any) -> int:
        return sum(1 for issue in validate_master(raw) if issue.severity == ERROR)

    if errors(yaml.safe_load(new_text)) > errors(yaml.safe_load(text)):
        raise MasterCVError("the change would make the master CV invalid; nothing was written")

    if backups_dir is not None:
        backup = Path(backups_dir) / f"master-cv-{_dt.datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.yaml"
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, backup)
        result.backup = str(backup)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(new_text, encoding="utf-8")
    tmp.replace(p)
    return result
