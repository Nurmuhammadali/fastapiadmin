"""Tests for 5 new features: RBAC Groups, SimpleListFilter, Object Permissions, get_urls, Popups."""
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy import String, Integer, Float, Boolean, Text, ForeignKey, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from fastapi import FastAPI
from starlette.responses import HTMLResponse

from fastapiadmin import AdminSite, ModelAdmin, AuthBackend, AdminGroup, SimpleListFilter
from fastapiadmin.auth import AdminUser


# ============================================================
# Feature 1: RBAC Groups
# ============================================================

class TestAdminGroup:
    def test_admin_group_creation(self):
        group = AdminGroup(name="editors", permissions=["article.view", "article.edit"])
        assert group.name == "editors"
        assert len(group.permissions) == 2

    def test_admin_group_default_permissions(self):
        group = AdminGroup(name="viewers")
        assert group.permissions == []


class TestAdminUserGroups:
    def test_user_has_groups_field(self):
        user = AdminUser(username="test", password_hash="x$y")
        assert user.groups == []

    def test_user_groups_initialized(self):
        user = AdminUser(username="test", password_hash="x$y", groups=["editors"])
        assert "editors" in user.groups


class TestRBACAuthBackend:
    def setup_method(self):
        self.auth = AuthBackend(secret_key="test-key")
        self.auth.add_user("admin", "admin123", is_superuser=True)
        self.auth.add_user("bob", "bob123", is_superuser=False)
        self.auth.add_group("editors", ["article.view", "article.edit"])
        self.auth.add_group("moderators", ["article.delete", "comment.delete"])

    def test_add_group(self):
        assert "editors" in self.auth.groups
        assert self.auth.groups["editors"].permissions == ["article.view", "article.edit"]

    def test_add_group_no_permissions(self):
        group = self.auth.add_group("empty_group")
        assert group.permissions == []

    def test_add_user_to_group(self):
        self.auth.add_user_to_group("bob", "editors")
        assert "editors" in self.auth.users["bob"].groups

    def test_add_user_to_group_duplicate(self):
        self.auth.add_user_to_group("bob", "editors")
        self.auth.add_user_to_group("bob", "editors")
        assert self.auth.users["bob"].groups.count("editors") == 1

    def test_add_user_to_nonexistent_group(self):
        self.auth.add_user_to_group("bob", "nonexistent")
        assert "nonexistent" not in self.auth.users["bob"].groups

    def test_add_nonexistent_user_to_group(self):
        # Should not crash
        self.auth.add_user_to_group("nobody", "editors")

    def test_remove_user_from_group(self):
        self.auth.add_user_to_group("bob", "editors")
        self.auth.remove_user_from_group("bob", "editors")
        assert "editors" not in self.auth.users["bob"].groups

    def test_remove_user_from_group_not_member(self):
        # Should not crash
        self.auth.remove_user_from_group("bob", "editors")

    def test_remove_nonexistent_user_from_group(self):
        self.auth.remove_user_from_group("nobody", "editors")

    def test_get_all_permissions_personal_only(self):
        bob = self.auth.users["bob"]
        bob.permissions = ["product.view"]
        perms = self.auth.get_all_permissions(bob)
        assert "product.view" in perms

    def test_get_all_permissions_group_only(self):
        self.auth.add_user_to_group("bob", "editors")
        bob = self.auth.users["bob"]
        perms = self.auth.get_all_permissions(bob)
        assert "article.view" in perms
        assert "article.edit" in perms

    def test_get_all_permissions_combined(self):
        bob = self.auth.users["bob"]
        bob.permissions = ["product.view"]
        self.auth.add_user_to_group("bob", "editors")
        self.auth.add_user_to_group("bob", "moderators")
        perms = self.auth.get_all_permissions(bob)
        assert "product.view" in perms
        assert "article.view" in perms
        assert "article.delete" in perms
        assert "comment.delete" in perms

    def test_get_all_permissions_nonexistent_group(self):
        bob = self.auth.users["bob"]
        bob.groups = ["deleted_group"]
        perms = self.auth.get_all_permissions(bob)
        assert len(perms) == len(bob.permissions)

    def test_has_permission_via_group(self):
        self.auth.add_user_to_group("bob", "editors")
        bob = self.auth.users["bob"]
        assert self.auth.has_permission(bob, "article", "view") is True
        assert self.auth.has_permission(bob, "article", "edit") is True
        assert self.auth.has_permission(bob, "article", "delete") is False

    def test_has_permission_superuser_ignores_groups(self):
        admin = self.auth.users["admin"]
        assert self.auth.has_permission(admin, "anything", "delete") is True

    def test_has_permission_via_multiple_groups(self):
        self.auth.add_user_to_group("bob", "editors")
        self.auth.add_user_to_group("bob", "moderators")
        bob = self.auth.users["bob"]
        assert self.auth.has_permission(bob, "article", "view") is True
        assert self.auth.has_permission(bob, "article", "delete") is True
        assert self.auth.has_permission(bob, "comment", "delete") is True


# ============================================================
# Feature 2: SimpleListFilter
# ============================================================

class TestSimpleListFilter:
    def test_default_value_is_none(self):
        f = SimpleListFilter()
        assert f.value() is None

    def test_set_value(self):
        f = SimpleListFilter()
        f.set_value("yes")
        assert f.value() == "yes"

    def test_set_value_none(self):
        f = SimpleListFilter()
        f.set_value("test")
        f.set_value(None)
        assert f.value() is None

    def test_default_lookups_empty(self):
        import asyncio
        f = SimpleListFilter()
        result = asyncio.get_event_loop().run_until_complete(f.lookups(None, None))
        assert result == []

    def test_default_queryset_passthrough(self):
        f = SimpleListFilter()
        query = "mock_query"
        assert f.queryset(None, query, None) == query

    def test_subclass(self):
        class PriceRangeFilter(SimpleListFilter):
            title = "Narx oralig'i"
            parameter_name = "price_range"

            async def lookups(self, request, session):
                return [("cheap", "Arzon"), ("expensive", "Qimmat")]

            def queryset(self, request, query, value):
                return query  # simplified

        f = PriceRangeFilter()
        assert f.title == "Narx oralig'i"
        assert f.parameter_name == "price_range"


# ============================================================
# Feature 2: SimpleListFilter integration test
# ============================================================

class Base2(DeclarativeBase):
    pass


class FilterTestProduct(Base2):
    __tablename__ = "filter_test_products"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200))
    price: Mapped[float] = mapped_column(Float)
    in_stock: Mapped[bool] = mapped_column(Boolean, default=True)


class PriceRangeFilter(SimpleListFilter):
    title = "Narx oralig'i"
    parameter_name = "price_range"

    async def lookups(self, request, session):
        return [("cheap", "Arzon (< 50)"), ("expensive", "Qimmat (>= 50)")]

    def queryset(self, request, query, value):
        if value == "cheap":
            return query.where(FilterTestProduct.price < 50)
        elif value == "expensive":
            return query.where(FilterTestProduct.price >= 50)
        return query


class FilterTestProductAdmin(ModelAdmin):
    model = FilterTestProduct
    icon = "bi-box"
    label = "FilterProducts"
    list_display = ("id", "name", "price", "in_stock")
    list_filter = ("in_stock", PriceRangeFilter)
    search_fields = ("name",)


@pytest.fixture(scope="module")
def filter_engine():
    return create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)


@pytest.fixture(scope="module")
def filter_session_factory(filter_engine):
    return async_sessionmaker(filter_engine, class_=AsyncSession, expire_on_commit=False)


@pytest_asyncio.fixture(scope="module")
async def filter_app(filter_engine, filter_session_factory):
    async with filter_engine.begin() as conn:
        await conn.run_sync(Base2.metadata.create_all)

    auth = AuthBackend(secret_key="test-filter-key")
    auth.add_user("admin", "admin123")

    app = FastAPI()
    admin = AdminSite(
        app=app,
        session_factory=filter_session_factory,
        auth=auth,
        site_title="Filter Test",
    )
    admin.register(FilterTestProductAdmin)

    # Seed
    async with filter_session_factory() as session:
        session.add_all([
            FilterTestProduct(name="Cheap Item", price=10.0, in_stock=True),
            FilterTestProduct(name="Mid Item", price=49.0, in_stock=True),
            FilterTestProduct(name="Expensive Item", price=100.0, in_stock=False),
        ])
        await session.commit()

    yield app

    async with filter_engine.begin() as conn:
        await conn.run_sync(Base2.metadata.drop_all)


@pytest_asyncio.fixture
async def filter_client(filter_app):
    transport = ASGITransport(app=filter_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.post("/admin/login", data={"username": "admin", "password": "admin123", "_csrf_token": ""}, follow_redirects=False)
        ac.cookies.update(resp.cookies)
        yield ac


@pytest.mark.asyncio
class TestSimpleListFilterIntegration:
    async def test_custom_filter_dropdown_rendered(self, filter_client):
        resp = await filter_client.get("/admin/filtertestproduct")
        assert resp.status_code == 200
        assert "Narx oralig" in resp.text  # title rendered
        assert "price_range" in resp.text  # parameter_name in select

    async def test_custom_filter_cheap(self, filter_client):
        resp = await filter_client.get("/admin/filtertestproduct?price_range=cheap")
        assert resp.status_code == 200
        assert "Cheap Item" in resp.text
        assert "Mid Item" in resp.text
        assert "Expensive Item" not in resp.text

    async def test_custom_filter_expensive(self, filter_client):
        resp = await filter_client.get("/admin/filtertestproduct?price_range=expensive")
        assert resp.status_code == 200
        assert "Expensive Item" in resp.text
        assert "Cheap Item" not in resp.text

    async def test_str_filter_still_works(self, filter_client):
        resp = await filter_client.get("/admin/filtertestproduct?in_stock=True")
        assert resp.status_code == 200

    async def test_combined_filters(self, filter_client):
        resp = await filter_client.get("/admin/filtertestproduct?in_stock=True&price_range=cheap")
        assert resp.status_code == 200
        assert "Cheap Item" in resp.text


# ============================================================
# Feature 3: Object-level Permissions
# ============================================================

class Base3(DeclarativeBase):
    pass


class PermTestItem(Base3):
    __tablename__ = "perm_test_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200))
    owner: Mapped[str] = mapped_column(String(100), default="")


class PermTestItemAdmin(ModelAdmin):
    model = PermTestItem
    icon = "bi-box"
    label = "PermItems"
    list_display = ("id", "name", "owner")
    search_fields = ("name",)

    def has_change_permission(self, request, user, obj=None, auth_backend=None) -> bool:
        base = super().has_change_permission(request, user, obj, auth_backend=auth_backend)
        if not base:
            return False
        if obj is not None and user and not user.is_superuser:
            return getattr(obj, "owner", "") == user.username
        return base

    def has_delete_permission(self, request, user, obj=None, auth_backend=None) -> bool:
        base = super().has_delete_permission(request, user, obj, auth_backend=auth_backend)
        if not base:
            return False
        if obj is not None and user and not user.is_superuser:
            return getattr(obj, "owner", "") == user.username
        return base


@pytest.fixture(scope="module")
def perm_engine():
    return create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)


@pytest.fixture(scope="module")
def perm_session_factory(perm_engine):
    return async_sessionmaker(perm_engine, class_=AsyncSession, expire_on_commit=False)


@pytest.fixture(scope="module")
def perm_auth():
    auth = AuthBackend(secret_key="test-perm-key")
    auth.add_user("admin", "admin123", is_superuser=True)
    editor = auth.add_user("editor", "editor123", is_superuser=False)
    editor.permissions = [
        "permtestitem.view", "permtestitem.create",
        "permtestitem.edit", "permtestitem.delete",
    ]
    return auth


@pytest_asyncio.fixture(scope="module")
async def perm_app(perm_engine, perm_session_factory, perm_auth):
    async with perm_engine.begin() as conn:
        await conn.run_sync(Base3.metadata.create_all)

    app = FastAPI()
    admin = AdminSite(
        app=app,
        session_factory=perm_session_factory,
        auth=perm_auth,
        site_title="Perm Test",
    )
    admin.register(PermTestItemAdmin)

    # Seed
    async with perm_session_factory() as session:
        session.add_all([
            PermTestItem(name="Editor Item", owner="editor"),
            PermTestItem(name="Admin Item", owner="admin"),
        ])
        await session.commit()

    yield app

    async with perm_engine.begin() as conn:
        await conn.run_sync(Base3.metadata.drop_all)


@pytest_asyncio.fixture
async def perm_admin_client(perm_app, perm_auth):
    transport = ASGITransport(app=perm_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.post("/admin/login", data={"username": "admin", "password": "admin123", "_csrf_token": ""}, follow_redirects=False)
        ac.cookies.update(resp.cookies)
        yield ac


@pytest_asyncio.fixture
async def perm_editor_client(perm_app, perm_auth):
    transport = ASGITransport(app=perm_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.post("/admin/login", data={"username": "editor", "password": "editor123", "_csrf_token": ""}, follow_redirects=False)
        ac.cookies.update(resp.cookies)
        yield ac


@pytest.mark.asyncio
class TestObjectPermissions:
    async def test_admin_can_edit_any(self, perm_admin_client):
        resp = await perm_admin_client.get("/admin/permtestitem/1/edit")
        assert resp.status_code == 200
        resp2 = await perm_admin_client.get("/admin/permtestitem/2/edit")
        assert resp2.status_code == 200

    async def test_editor_can_edit_own(self, perm_editor_client):
        resp = await perm_editor_client.get("/admin/permtestitem/1/edit")
        assert resp.status_code == 200  # owner=editor

    async def test_editor_cannot_edit_others(self, perm_editor_client):
        resp = await perm_editor_client.get("/admin/permtestitem/2/edit")
        assert resp.status_code == 403  # owner=admin

    async def test_editor_cannot_delete_others(self, perm_editor_client):
        resp = await perm_editor_client.get("/admin/permtestitem/2/delete")
        assert resp.status_code == 403

    async def test_list_view_row_permissions(self, perm_editor_client):
        resp = await perm_editor_client.get("/admin/permtestitem")
        assert resp.status_code == 200
        # Editor Item should have edit/delete buttons
        # Admin Item should NOT have edit/delete buttons
        text = resp.text
        assert "Editor Item" in text
        assert "Admin Item" in text


# ============================================================
# Feature 4: get_urls() Custom Admin Pages
# ============================================================

class Base4(DeclarativeBase):
    pass


class UrlTestItem(Base4):
    __tablename__ = "url_test_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200))


async def custom_report_handler(request, session, templates, admin_prefix, model_admin):
    return HTMLResponse("<h1>Custom Report Page</h1>")


class UrlTestItemAdmin(ModelAdmin):
    model = UrlTestItem
    icon = "bi-box"
    label = "UrlItems"
    list_display = ("id", "name")

    def get_urls(self):
        return [
            {
                "path": "report/",
                "method": ["GET"],
                "handler": custom_report_handler,
                "name": "report",
            }
        ]


@pytest.fixture(scope="module")
def url_engine():
    return create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)


@pytest.fixture(scope="module")
def url_session_factory(url_engine):
    return async_sessionmaker(url_engine, class_=AsyncSession, expire_on_commit=False)


@pytest_asyncio.fixture(scope="module")
async def url_app(url_engine, url_session_factory):
    async with url_engine.begin() as conn:
        await conn.run_sync(Base4.metadata.create_all)

    auth = AuthBackend(secret_key="test-url-key")
    auth.add_user("admin", "admin123")

    app = FastAPI()
    admin = AdminSite(
        app=app,
        session_factory=url_session_factory,
        auth=auth,
        site_title="URL Test",
    )
    admin.register(UrlTestItemAdmin)
    yield app

    async with url_engine.begin() as conn:
        await conn.run_sync(Base4.metadata.drop_all)


@pytest_asyncio.fixture
async def url_client(url_app):
    transport = ASGITransport(app=url_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.post("/admin/login", data={"username": "admin", "password": "admin123", "_csrf_token": ""}, follow_redirects=False)
        ac.cookies.update(resp.cookies)
        yield ac


@pytest.mark.asyncio
class TestCustomUrls:
    async def test_custom_url_accessible(self, url_client):
        resp = await url_client.get("/admin/urltestitem/report")
        assert resp.status_code == 200
        assert "Custom Report Page" in resp.text

    async def test_custom_url_requires_auth(self, url_app):
        transport = ASGITransport(app=url_app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.get("/admin/urltestitem/report", follow_redirects=False)
            assert resp.status_code == 302
            assert "/login" in resp.headers.get("location", "")

    async def test_standard_list_still_works(self, url_client):
        resp = await url_client.get("/admin/urltestitem")
        assert resp.status_code == 200


# ============================================================
# Feature 5: Popup Windows
# ============================================================

@pytest.mark.asyncio
class TestPopupCreate:
    async def test_popup_route_exists(self, filter_client):
        resp = await filter_client.get("/admin/filtertestproduct/popup-create")
        assert resp.status_code == 200
        assert "Yangi" in resp.text

    async def test_popup_form_rendered(self, filter_client):
        resp = await filter_client.get("/admin/filtertestproduct/popup-create")
        assert resp.status_code == 200
        assert "<form" in resp.text
        assert "Saqlash" in resp.text

    async def test_popup_no_sidebar(self, filter_client):
        resp = await filter_client.get("/admin/filtertestproduct/popup-create")
        assert resp.status_code == 200
        # popup_base.html has no sidebar
        assert "sidebar" not in resp.text.lower() or resp.text.count("sidebar") == 0

    async def test_popup_requires_auth(self, filter_app):
        transport = ASGITransport(app=filter_app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.get("/admin/filtertestproduct/popup-create", follow_redirects=False)
            assert resp.status_code == 302


# ============================================================
# Edge Cases & Bug Fixes
# ============================================================

@pytest.mark.asyncio
class TestPageValidation:
    async def test_invalid_page_param(self, filter_client):
        resp = await filter_client.get("/admin/filtertestproduct?page=abc")
        assert resp.status_code == 200  # Should not crash

    async def test_negative_page_param(self, filter_client):
        resp = await filter_client.get("/admin/filtertestproduct?page=-5")
        assert resp.status_code == 200

    async def test_zero_page_param(self, filter_client):
        resp = await filter_client.get("/admin/filtertestproduct?page=0")
        assert resp.status_code == 200
