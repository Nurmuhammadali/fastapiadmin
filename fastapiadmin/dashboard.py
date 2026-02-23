from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass
class DashboardWidget:
    title: str
    template: str = "widget_card.html"
    icon: str = "bi-info-circle"
    color: str = "primary"
    order: int = 0

    async def get_value(self) -> Any:
        return ""


@dataclass
class CountWidget(DashboardWidget):
    """Model yozuvlari sonini ko'rsatuvchi widget."""
    model: Any = None
    session_factory: Any = None
    template: str = "widget_count.html"
    icon: str = "bi-collection"
    label: str = ""
    filter_func: Optional[Callable] = None

    async def get_value(self) -> int:
        if not self.model or not self.session_factory:
            return 0
        from sqlalchemy import select, func
        async with self.session_factory() as session:
            q = select(func.count()).select_from(self.model)
            result = await session.execute(q)
            return result.scalar() or 0


@dataclass
class ChartWidget(DashboardWidget):
    """Grafik ko'rsatuvchi widget."""
    chart_type: str = "bar"  # bar, line, pie, doughnut
    template: str = "widget_chart.html"
    icon: str = "bi-bar-chart"
    labels: list[str] = field(default_factory=list)
    data: list[float] = field(default_factory=list)
    data_func: Optional[Callable] = None

    async def get_value(self) -> dict:
        if self.data_func:
            result = await self.data_func()
            return result
        return {"labels": self.labels, "data": self.data, "type": self.chart_type}
