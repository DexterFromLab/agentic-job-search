"""FastAPI dependencies shared by the API and the dashboard."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlmodel import Session

from ..config import DataPaths


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session:
        yield session


def get_paths(request: Request) -> DataPaths:
    return request.app.state.paths


SessionDep = Annotated[Session, Depends(get_session)]
PathsDep = Annotated[DataPaths, Depends(get_paths)]
