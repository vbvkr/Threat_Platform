"""Shared endpoint dependencies."""

import ipaddress
from typing import Annotated, Literal

from fastapi import Depends, Query
from sqlalchemy.orm import Session

from app.core.errors import AppError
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


def ip_address(address: Annotated[str | None, Query(max_length=45, description="Source or destination IP")] = None) -> str | None:
    if address is None:
        return None
    try:
        return str(ipaddress.ip_address(address))
    except ValueError as exc:
        raise AppError("invalid_address", "The address is not a valid IPv4 or IPv6 address.", 422) from exc


Address = Annotated[str | None, Depends(ip_address)]


def like(text: str) -> str:
    """A LIKE pattern that treats the user's text literally (use with escape='\\\\')."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"
