"""Admin audit log — o'zgarishlar tarixi."""
import json
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import String, Integer, Text, DateTime, select, func, inspect as sa_inspect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.ext.asyncio import AsyncSession


class AdminLogBase(DeclarativeBase):
    pass


class AdminLogEntry(AdminLogBase):
    """Admin panel o'zgarishlar log yozuvi."""
    __tablename__ = "admin_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user: Mapped[str] = mapped_column(String(200), default="")
    model_name: Mapped[str] = mapped_column(String(200))
    object_id: Mapped[str] = mapped_column(String(200))
    object_repr: Mapped[str] = mapped_column(String(500), default="")
    action: Mapped[str] = mapped_column(String(50))  # create, edit, delete
    changes: Mapped[str] = mapped_column(Text, default="{}")  # JSON: {"field": {"old": x, "new": y}}
    timestamp: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )


def _serialize_value(val: Any) -> Any:
    """Qiymatni JSON ga mos formatga o'tkazish."""
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.isoformat()
    if isinstance(val, (int, float, bool, str)):
        return val
    return str(val)


def compute_changes(old_data: dict, new_data: dict) -> dict:
    """Eski va yangi ma'lumotlar orasidagi farqni aniqlash."""
    changes = {}
    all_keys = set(old_data.keys()) | set(new_data.keys())
    for key in all_keys:
        old_val = _serialize_value(old_data.get(key))
        new_val = _serialize_value(new_data.get(key))
        if old_val != new_val:
            changes[key] = {"old": old_val, "new": new_val}
    return changes


async def log_action(
    session: AsyncSession,
    user: str,
    model_name: str,
    object_id: str,
    action: str,
    changes: Optional[dict] = None,
    object_repr: str = "",
) -> None:
    """Log yozuvini saqlash."""
    entry = AdminLogEntry(
        user=user,
        model_name=model_name,
        object_id=str(object_id),
        object_repr=object_repr,
        action=action,
        changes=json.dumps(changes or {}, ensure_ascii=False, default=str),
    )
    session.add(entry)


async def get_object_history(
    session: AsyncSession,
    model_name: str,
    object_id: str,
) -> list[AdminLogEntry]:
    """Berilgan ob'ektning tarixini olish."""
    query = (
        select(AdminLogEntry)
        .where(AdminLogEntry.model_name == model_name)
        .where(AdminLogEntry.object_id == str(object_id))
        .order_by(AdminLogEntry.timestamp.desc())
    )
    result = await session.execute(query)
    return result.scalars().all()


async def get_recent_actions(
    session: AsyncSession,
    limit: int = 20,
    user: Optional[str] = None,
) -> list[AdminLogEntry]:
    """Oxirgi amallarni olish."""
    query = select(AdminLogEntry).order_by(AdminLogEntry.timestamp.desc()).limit(limit)
    if user:
        query = query.where(AdminLogEntry.user == user)
    result = await session.execute(query)
    return result.scalars().all()
