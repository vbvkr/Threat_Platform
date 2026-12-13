"""Shared endpoint dependencies."""

from typing import Annotated, Literal

from fastapi import Depends, Query
from sqlalchemy.orm import Session

from app.database.listing import PageParams
from app.database.session import get_db

Db = Annotated[Session, Depends(get_db)]


def page_params(
    page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 25,
    sort: Annotated[str | None, Query(max_length=50, description="Column to sort by")] = None,
    order: Literal["asc", "desc"] = "desc",
) -> PageParams:
    return PageParams(page, page_size, sort, order)


Paging = Annotated[PageParams, Depends(page_params)]


def like(text: str) -> str:
    """A LIKE pattern that treats the user's text literally (use with escape='\\\\')."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"
