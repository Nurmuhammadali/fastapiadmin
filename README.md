# FastAPI Adminka

Django-style admin panel for FastAPI with SQLAlchemy 2.0.

```
pip install fastapi-adminka
```

## Quick Start

```python
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy import String, Integer, Boolean

from fastapiadmin import AdminSite, ModelAdmin, AuthBackend

# Models
class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

# Admin
class UserAdmin(ModelAdmin):
    model = User
    list_display = ("id", "name", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name",)

# App
app = FastAPI()
engine = create_async_engine("sqlite+aiosqlite:///app.db")
session_factory = async_sessionmaker(engine, class_=AsyncSession)

auth = AuthBackend(secret_key="your-secret-key")
auth.add_user("admin", "admin123")

admin = AdminSite(app=app, session_factory=session_factory, auth=auth)
admin.register(UserAdmin)
```

Open `http://localhost:8000/admin/` and login.

## Features

- **CRUD** - list, create, edit, delete with pagination
- **list_display, list_display_links, list_filter, search_fields** - Django-style config
- **list_editable** - edit fields directly in list view
- **Fieldsets** - group form fields into sections
- **Inline editing** - edit related models in parent form
- **Foreign key** - select widget with autocomplete support
- **M2M fields** - dual-panel filter widget (filter_horizontal/filter_vertical)
- **File upload** - file fields with upload directory config
- **Export** - CSV and Excel export
- **Bulk actions** - select and act on multiple rows
- **Date hierarchy** - date-based drill-down navigation
- **Ordering** - sortable columns with sortable_by restriction
- **Validators** - field-level and clean_<field> validation
- **Readonly fields** - non-editable fields in forms
- **Prepopulated fields** - auto-fill fields (e.g. slug from title)
- **save_as** - "Save as new" button in edit forms
- **save_on_top** - save buttons at top of form
- **view_on_site** - link to frontend page
- **Dashboard** - CountWidget, ChartWidget
- **History** - audit log per object
- **Auth** - login, permissions, CSRF protection
- **RBAC Groups** - group-based permissions
- **Object-level permissions** - per-object has_change/delete_permission
- **Custom filters** - SimpleListFilter class
- **Custom admin pages** - get_urls() for custom views
- **Popup create** - add related objects in popup window
- **Dark mode** - toggle light/dark theme
- **Responsive** - Bootstrap 5 sidebar layout

## RBAC Groups

```python
auth = AuthBackend(secret_key="secret")
auth.add_user("admin", "pass", is_superuser=True)
editor = auth.add_user("editor", "pass", is_superuser=False)

auth.add_group("editors", ["article.view", "article.create", "article.edit"])
auth.add_user_to_group("editor", "editors")
```

## Custom Filters

```python
from fastapiadmin import SimpleListFilter

class PriceRangeFilter(SimpleListFilter):
    title = "Price Range"
    parameter_name = "price_range"

    async def lookups(self, request, session):
        return [("cheap", "Under $50"), ("expensive", "$50+")]

    def queryset(self, request, query, value):
        if value == "cheap":
            return query.where(Product.price < 50)
        elif value == "expensive":
            return query.where(Product.price >= 50)
        return query

class ProductAdmin(ModelAdmin):
    model = Product
    list_filter = ("in_stock", PriceRangeFilter)
```

## Object-level Permissions

```python
class ArticleAdmin(ModelAdmin):
    model = Article

    def has_change_permission(self, request, user, obj=None, auth_backend=None):
        base = super().has_change_permission(request, user, obj, auth_backend=auth_backend)
        if obj and user and not user.is_superuser:
            return obj.author_id == user.id
        return base
```

## Custom Admin Pages

```python
class ReportAdmin(ModelAdmin):
    model = Order

    def get_urls(self):
        return [{
            "path": "report/",
            "method": ["GET"],
            "handler": self.report_view,
            "name": "report",
        }]

    async def report_view(self, request, session, templates, admin_prefix, model_admin):
        return HTMLResponse("<h1>Sales Report</h1>")
```

## License

MIT
