"""Shared pagination and sorting for list endpoints."""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError


@dataclass
class PageParams:
    page: int
    page_size: int
    sort: str | None
    order: str


def paginate(
    session: Session, stmt: Select, params: PageParams, sortable: dict[str, Any], default: str
) -> dict[str, Any]:
    """Run a filtered single-entity select with a whitelisted sort column."""
    key = params.sort or default
    if key not in sortable:
        raise AppError("invalid_sort", f"Cannot sort by '{key}'.", 422, {"allowed": sorted(sortable)})
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    ordering = sortable[key].asc() if params.order == "asc" else sortable[key].desc()
    primary_key = stmt.column_descriptions[0]["entity"].id
    rows = session.scalars(
        stmt.order_by(ordering.nulls_last(), primary_key)
        .offset((params.page - 1) * params.page_size)
        .limit(params.page_size)
    ).all()
    return {
        "items": rows,
        "total": total,
        "page": params.page,
        "page_size": params.page_size,
        "pages": -(-total // params.page_size),
    }
