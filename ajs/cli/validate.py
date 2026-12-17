"""`ajs validate evaluations|offers|companies FILE`: check JSON files without storing anything."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from ._common import add_parser, emit, get_paths, group, load_profile_for, read_json_input


def register(subparsers: Any) -> None:
    actions = group(subparsers, "validate", "check JSON files before importing them (nothing is stored)")
    for name, help_text in (
        ("evaluations", "evaluator output (list, or {batch_id, evaluations})"),
        ("offers", "offers for `ajs offers add` (object or list); also reports known duplicates"),
        ("companies", "companies (object or list)"),
    ):
        parser = add_parser(actions, name, help=help_text)
        parser.add_argument("file", help="JSON file, - = standard input")
        if name == "evaluations":
            parser.add_argument("--batch", help="exported batch file, to check coverage")
            parser.add_argument(
                "--allow-partial", action="store_true",
                help="report requested offers without an evaluation as a warning instead of an error",
            )
        parser.set_defaults(func=run, kind=name)


@contextmanager
def _scratch_session() -> Iterator[Any]:
    """A session that never commits: the real database when initialized, else an empty in-memory one."""
    from sqlmodel import Session, SQLModel

    import ajs.models  # noqa: F401
    from ..db import make_engine, open_session

    paths = get_paths()
    if paths.db_file.is_file():
        with open_session(paths) as session:
            try:
                yield session
            finally:
                session.rollback()
        return
    engine = make_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def run(args: argparse.Namespace) -> int:
    from ..services.errors import ServiceError

    document = read_json_input(args.file)
    errors: list[str] = []
    warnings: list[str] = []
    info: dict[str, Any] = {}
    with _scratch_session() as session:
        if args.kind == "evaluations":
            from pathlib import Path

            from ..services.evaluations import find_batch_file, parse_import_document, requested_ids_from_batch, validate_rows

            try:
                rows, batch_id, requested = parse_import_document(document)
                # Same coverage check as `ajs eval import`: the batch is found next to the result by batch_id.
                batch_file = Path(args.batch).expanduser() if args.batch else (
                    find_batch_file(Path(args.file).expanduser(), batch_id) if args.file != "-" else None
                )
                if batch_file is not None:
                    requested = requested_ids_from_batch(batch_file)
                info["batch_file"] = str(batch_file) if batch_file else None
                _, report = validate_rows(session, rows, requested=requested, allow_partial=args.allow_partial)
                errors += report.errors
                warnings += report.warnings
                info.update({"rows": len(rows), "batch_id": batch_id, "missing_offer_ids": report.missing})
            except ServiceError as exc:
                errors.append(exc.message)
        else:
            items = document if isinstance(document, list) else [document]
            info = {"items": len(items), "duplicates": []}
            for index, item in enumerate(items):
                where = f"{args.kind[:-1]} #{index + 1}"
                if not isinstance(item, dict):
                    errors.append(f"{where}: expected a JSON object")
                    continue
                try:
                    if args.kind == "offers":
                        from ..services.offers import add_offer

                        result = add_offer(session, item, profile=load_profile_for(get_paths()))
                        if result.duplicate:
                            info["duplicates"].append({"index": index + 1, "existing_id": result.offer.id, "reason": result.reason})
                    else:
                        from ..services.companies import add_company

                        result = add_company(session, item)
                        if result.duplicate:
                            info["duplicates"].append({"index": index + 1, "existing_id": result.company.id})
                except ServiceError as exc:
                    errors.append(f"{where}: {exc.message}")
                    errors += [f"{where}: {d}" for d in exc.details]
            if info["duplicates"]:
                warnings.append(f"{len(info['duplicates'])} item(s) are already in the database and would not be added again")
        session.rollback()
    data = {"ok": not errors, "kind": args.kind, "errors": errors, "warnings": warnings, **info}

    def text() -> str:
        lines = [f"{args.file}: " + ("OK" if not errors else f"{len(errors)} problem(s)")]
        lines += [f"  error: {e}" for e in errors]
        lines += [f"  warning: {w}" for w in warnings]
        return "\n".join(lines)

    emit(args, data, text)
    return 0 if not errors else 1
