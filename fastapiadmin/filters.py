from typing import Any, Optional
from sqlalchemy import Select, String, Integer, Float, Boolean, Date, DateTime, or_, extract, select
from sqlalchemy.orm import DeclarativeBase


class SimpleListFilter:
    """Django-style custom list filter base class."""

    title: str = ""  # Display title
    parameter_name: str = ""  # URL query parameter name

    def __init__(self):
        self._value: Optional[str] = None

    def value(self) -> Optional[str]:
        return self._value

    def set_value(self, val: Optional[str]) -> None:
        self._value = val

    async def lookups(self, request, session) -> list[tuple[str, str]]:
        """Return a list of (value, label) tuples for filter choices."""
        return []

    def queryset(self, request, query: Select, value: Optional[str]) -> Select:
        """Return the filtered queryset."""
        return query


def _escape_like(value: str) -> str:
    """LIKE/ILIKE uchun maxsus belgilarni escape qilish."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def apply_search(query: Select, model: type[DeclarativeBase], search_fields: list[str], search: str) -> Select:
    if not search or not search_fields:
        return query
    safe_search = _escape_like(search)
    conditions = []
    for field_name in search_fields:
        col = getattr(model, field_name, None)
        if col is not None:
            conditions.append(col.cast(String).ilike(f"%{safe_search}%", escape="\\"))
    if conditions:
        query = query.where(or_(*conditions))
    return query


def _cast_filter_value(model: type[DeclarativeBase], field_name: str, value: Any) -> Any:
    """Filter qiymatini column type ga moslashtirish."""
    from sqlalchemy import inspect as _sa_inspect
    try:
        mapper = _sa_inspect(model)
        for c in mapper.columns:
            if c.key == field_name:
                type_name = type(c.type).__name__.lower()
                if "bool" in type_name:
                    if isinstance(value, str):
                        return value.lower() in ("true", "1", "yes", "on")
                    return bool(value)
                if "int" in type_name:
                    return int(value)
                if "float" in type_name or "numeric" in type_name:
                    return float(value)
                break
    except (ValueError, TypeError):
        pass
    return value


def apply_filters(query: Select, model: type[DeclarativeBase], filters: dict[str, Any]) -> Select:
    for field_name, value in filters.items():
        if value is None or value == "":
            continue
        col = getattr(model, field_name, None)
        if col is None:
            continue

        # Maxsus operatorlar: field__gte, field__lte, field__contains
        if "__" in field_name:
            parts = field_name.rsplit("__", 1)
            real_field, op = parts
            col = getattr(model, real_field, None)
            if col is None:
                continue
            casted = _cast_filter_value(model, real_field, value)
            if op == "gte":
                query = query.where(col >= casted)
            elif op == "lte":
                query = query.where(col <= casted)
            elif op == "contains":
                query = query.where(col.ilike(f"%{_escape_like(str(value))}%", escape="\\"))
            elif op == "exact":
                query = query.where(col == casted)
        else:
            casted = _cast_filter_value(model, field_name, value)
            query = query.where(col == casted)
    return query


def apply_ordering(query: Select, model: type[DeclarativeBase], order_by: str | None, order_dir: str = "asc") -> Select:
    if not order_by:
        return query
    col = getattr(model, order_by, None)
    if col is None:
        return query
    if order_dir == "desc":
        query = query.order_by(col.desc())
    else:
        query = query.order_by(col.asc())
    return query


# === Feature 5: Date Hierarchy ===

def apply_date_hierarchy(query: Select, model, field_name: str, params: dict) -> Select:
    """Date hierarchy parametrlariga ko'ra query ni filtrlash."""
    col = getattr(model, field_name, None)
    if col is None:
        return query

    year = params.get("dh_year")
    month = params.get("dh_month")
    day = params.get("dh_day")

    if year:
        query = query.where(extract("year", col) == int(year))
    if month:
        query = query.where(extract("month", col) == int(month))
    if day:
        query = query.where(extract("day", col) == int(day))

    return query


async def get_date_hierarchy_choices(session, model, field_name: str, base_query: Select, params: dict) -> dict:
    """Date hierarchy uchun mavjud yil/oy/kun larni olish."""
    col = getattr(model, field_name, None)
    if col is None:
        return {}

    year = params.get("dh_year")
    month = params.get("dh_month")
    day = params.get("dh_day")

    result = {
        "field": field_name,
        "year": year,
        "month": month,
        "day": day,
        "choices": [],
        "level": "year",
    }

    if not year:
        # Yillarni ko'rsatish
        q = select(extract("year", col).label("val")).select_from(base_query.subquery()).distinct().order_by("val")
        rows = (await session.execute(q)).all()
        result["choices"] = [{"value": int(r.val), "label": str(int(r.val))} for r in rows if r.val is not None]
        result["level"] = "year"
    elif not month:
        # Oylarni ko'rsatish
        sub = base_query.where(extract("year", col) == int(year))
        q = select(extract("month", col).label("val")).select_from(sub.subquery()).distinct().order_by("val")
        rows = (await session.execute(q)).all()
        month_names = ["", "Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun",
                       "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"]
        result["choices"] = [{"value": int(r.val), "label": month_names[int(r.val)]} for r in rows if r.val is not None]
        result["level"] = "month"
    elif not day:
        # Kunlarni ko'rsatish
        sub = base_query.where(extract("year", col) == int(year)).where(extract("month", col) == int(month))
        q = select(extract("day", col).label("val")).select_from(sub.subquery()).distinct().order_by("val")
        rows = (await session.execute(q)).all()
        result["choices"] = [{"value": int(r.val), "label": str(int(r.val))} for r in rows if r.val is not None]
        result["level"] = "day"
    else:
        # Kun tanlangan — boshqa tanlov yo'q
        result["level"] = "done"

    return result
