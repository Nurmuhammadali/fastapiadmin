import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from fastapi import FastAPI
from datetime import datetime, timezone

from sqlalchemy import String, Integer, Float, Boolean, Text, DateTime, ForeignKey
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from fastapiadmin import AdminSite, ModelAdmin, InlineAdmin, AuthBackend


# Test modellari
class Base(DeclarativeBase):
    pass


class TestUser(Base):
    __tablename__ = "test_users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(100), unique=True)
    email: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class TestCategory(Base):
    __tablename__ = "test_categories"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200))


class TestArticle(Base):
    __tablename__ = "test_articles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(300))
    content: Mapped[str] = mapped_column(Text, nullable=True)
    author_id: Mapped[int] = mapped_column(Integer, ForeignKey("test_users.id"), nullable=True)
    category_id: Mapped[int] = mapped_column(Integer, ForeignKey("test_categories.id"), nullable=True)
    published: Mapped[bool] = mapped_column(Boolean, default=False)


class TestComment(Base):
    __tablename__ = "test_comments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    article_id: Mapped[int] = mapped_column(Integer, ForeignKey("test_articles.id"))
    text: Mapped[str] = mapped_column(Text)
    author_name: Mapped[str] = mapped_column(String(100))


class TestProduct(Base):
    __tablename__ = "test_products"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200))
    price: Mapped[float] = mapped_column(Float)
    in_stock: Mapped[bool] = mapped_column(Boolean, default=True)


# Validator
def validate_email(value):
    if value and "@" not in str(value):
        raise ValueError("Email formatida bo'lishi kerak")


# Inline
class CommentInlineTest(InlineAdmin):
    model = TestComment
    fk_field = "article_id"
    fields = ("author_name", "text")
    extra = 1


# ModelAdmin'lar
class TestUserAdmin(ModelAdmin):
    model = TestUser
    icon = "bi-people"
    label = "Foydalanuvchilar"
    list_display = ("id", "username", "email", "is_active")
    list_display_links = ("username",)
    list_filter = ("is_active",)
    search_fields = ("username", "email")
    validators = {"email": [validate_email]}


class TestCategoryAdmin(ModelAdmin):
    model = TestCategory
    icon = "bi-tags"
    label = "Kategoriyalar"
    list_display = ("id", "name")
    list_display_links = ("name",)


class TestArticleAdmin(ModelAdmin):
    model = TestArticle
    icon = "bi-newspaper"
    label = "Maqolalar"
    list_display = ("id", "title", "author_id", "published")
    list_display_links = ("title",)
    list_filter = ("published",)
    search_fields = ("title", "content")
    inlines = [CommentInlineTest]


class TestProductAdmin(ModelAdmin):
    model = TestProduct
    icon = "bi-box"
    label = "Mahsulotlar"
    list_display = ("id", "name", "price", "in_stock")
    list_display_links = ("name",)
    list_filter = ("in_stock",)
    search_fields = ("name",)
    can_export = True


@pytest.fixture(scope="session")
def engine():
    return create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)


@pytest.fixture(scope="session")
def session_factory(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@pytest_asyncio.fixture(scope="session")
async def setup_db(engine):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture(scope="session")
def auth():
    a = AuthBackend(secret_key="test-secret-key")
    a.add_user("admin", "admin123")
    editor = a.add_user("editor", "editor123", is_superuser=False)
    editor.permissions = ["testarticle.view", "testarticle.create", "testarticle.edit"]
    return a


@pytest.fixture(scope="session")
def app(session_factory, auth):
    test_app = FastAPI()
    admin = AdminSite(
        app=test_app,
        session_factory=session_factory,
        auth=auth,
        site_title="Test Admin",
    )
    admin.register(TestUserAdmin)
    admin.register(TestCategoryAdmin)
    admin.register(TestArticleAdmin)
    admin.register(TestProductAdmin)
    return test_app


@pytest_asyncio.fixture
async def client(app, setup_db):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def admin_client(app, setup_db, auth):
    """Pre-authenticated client with CSRF token support."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # Login
        resp = await ac.post("/admin/login", data={"username": "admin", "password": "admin123", "_csrf_token": ""}, follow_redirects=False)
        # Extract cookie
        cookies = resp.cookies
        ac.cookies.update(cookies)
        # CSRF token generatsiya qilish uchun helper
        token_value = cookies.get("admin_token", "anonymous")
        ac.csrf_token = auth.generate_csrf_token(token_value)
        yield ac


@pytest_asyncio.fixture
async def seed_data(session_factory, setup_db):
    """Test ma'lumotlarini qo'shish."""
    async with session_factory() as session:
        # Avvalgi ma'lumotlarni tekshirish
        from sqlalchemy import select, func
        count = (await session.execute(select(func.count()).select_from(TestUser))).scalar()
        if count == 0:
            cat = TestCategory(name="Test Category")
            session.add(cat)
            await session.flush()

            u1 = TestUser(username="testuser1", email="test1@example.com", is_active=True)
            u2 = TestUser(username="testuser2", email="test2@example.com", is_active=False)
            session.add_all([u1, u2])
            await session.flush()

            art = TestArticle(title="Test Article", content="Some content", author_id=u1.id, category_id=cat.id, published=True)
            session.add(art)
            await session.flush()

            session.add(TestComment(article_id=art.id, text="Test comment", author_name="Commenter"))

            session.add_all([
                TestProduct(name="Product A", price=10.0, in_stock=True),
                TestProduct(name="Product B", price=20.0, in_stock=False),
            ])

            await session.commit()
