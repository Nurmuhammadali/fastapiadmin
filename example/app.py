"""FastAdmin kutubxonasining namuna ilovasi."""
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from example.models import Base, User, Product, Article, Category, Comment, Tag, article_tags
from fastapiadmin import AdminSite, ModelAdmin, InlineAdmin, AuthBackend, CountWidget, ChartWidget

# Database
engine = create_async_engine("sqlite+aiosqlite:///./example.db", echo=True)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Namuna ma'lumotlarni qo'shish
    async with async_session() as session:
        from sqlalchemy import select, func
        count = (await session.execute(select(func.count()).select_from(User))).scalar()
        if count == 0:
            # Kategoriyalar
            cat1 = Category(name="Texnologiya", description="Texnologiya haqida maqolalar")
            cat2 = Category(name="Dasturlash", description="Dasturlash haqida maqolalar")
            session.add_all([cat1, cat2])
            await session.flush()

            # Foydalanuvchilar
            user1 = User(username="admin", email="admin@example.com", is_active=True)
            user2 = User(username="user1", email="user1@example.com", is_active=True)
            user3 = User(username="user2", email="user2@example.com", is_active=False)
            session.add_all([user1, user2, user3])
            await session.flush()

            # Mahsulotlar
            session.add_all([
                Product(name="Laptop", description="Zamonaviy noutbuk", price=999.99, in_stock=True),
                Product(name="Telefon", description="Smartfon", price=599.99, in_stock=True),
                Product(name="Naushnik", description="Simsiz naushnik", price=149.99, in_stock=False),
            ])

            # Maqolalar (FK bilan)
            art1 = Article(title="FastAPI haqida", content="FastAPI zamonaviy framework...", author_id=user1.id, category_id=cat1.id, published=True)
            art2 = Article(title="Python 3.12", content="Python yangi versiyasi...", author_id=user2.id, category_id=cat2.id, published=False)
            session.add_all([art1, art2])
            await session.flush()

            # Teglar (M2M namuna)
            tag1 = Tag(name="Python")
            tag2 = Tag(name="FastAPI")
            tag3 = Tag(name="Web")
            tag4 = Tag(name="Backend")
            session.add_all([tag1, tag2, tag3, tag4])
            await session.flush()

            # Maqolalarga teglar biriktirish (M2M)
            art1.tags = [tag1, tag2, tag3]
            art2.tags = [tag1, tag4]

            # Izohlar (inline namuna)
            session.add_all([
                Comment(article_id=art1.id, text="Ajoyib maqola!", author_name="Foydalanuvchi1"),
                Comment(article_id=art1.id, text="Juda foydali!", author_name="Foydalanuvchi2"),
            ])

            await session.commit()

    yield
    await engine.dispose()


app = FastAPI(title="FastAdmin Example", lifespan=lifespan)

# Auth sozlash
auth = AuthBackend(secret_key="super-secret-key-change-in-production")
auth.add_user("admin", "admin123")

# Cheklangan ruxsatli foydalanuvchi
editor = auth.add_user("editor", "editor123", is_superuser=False)
editor.permissions = [
    "article.view", "article.create", "article.edit",
    "category.view",
    "user.view",
]

# Admin panel yaratish
admin = AdminSite(
    app=app,
    session_factory=async_session,
    auth=auth,
    site_title="FastAdmin Demo",
)


# Validatsiya funksiyalari
def validate_email(value):
    if value and "@" not in str(value):
        raise ValueError("Email formatida bo'lishi kerak (@ belgisi bo'lishi shart)")


def validate_price_positive(value):
    if value is not None and float(value) < 0:
        raise ValueError("Narx 0 dan kichik bo'lishi mumkin emas")


# Inline admin
class CommentInline(InlineAdmin):
    model = Comment
    fk_field = "article_id"
    fields = ("author_name", "text")
    extra = 1


# Model adminlarni ro'yxatdan o'tkazish
@admin.register
class UserAdmin(ModelAdmin):
    model = User
    icon = "bi-people"
    label = "Foydalanuvchilar"
    list_display = ("id", "username", "email", "is_active", "created_at")
    list_display_links = ("username",)
    list_filter = ("is_active",)
    search_fields = ("username", "email")
    list_per_page = 20
    validators = {"email": [validate_email]}


@admin.register
class CategoryAdmin(ModelAdmin):
    model = Category
    icon = "bi-tags"
    label = "Kategoriyalar"
    list_display = ("id", "name", "description")
    list_display_links = ("name",)
    search_fields = ("name",)


@admin.register
class ProductAdmin(ModelAdmin):
    model = Product
    icon = "bi-box-seam"
    label = "Mahsulotlar"
    list_display = ("id", "name", "price", "in_stock", "created_at")
    list_display_links = ("name",)
    list_filter = ("in_stock",)
    search_fields = ("name", "description")
    file_fields = {"image": "products"}
    can_export = True
    validators = {"price": [validate_price_positive]}

    def clean_name(self, value):
        if value and len(str(value)) < 2:
            raise ValueError("Nomi kamida 2 ta belgidan iborat bo'lishi kerak")
        return value


@admin.register
class TagAdmin(ModelAdmin):
    model = Tag
    icon = "bi-tag"
    label = "Teglar"
    list_display = ("id", "name")
    list_display_links = ("name",)
    search_fields = ("name",)


@admin.register
class ArticleAdmin(ModelAdmin):
    model = Article
    icon = "bi-newspaper"
    label = "Maqolalar"
    list_display = ("id", "title", "author_id", "category_id", "published", "created_at")
    list_display_links = ("title",)
    list_filter = ("published",)
    search_fields = ("title", "content")
    list_select_related = ("author_rel", "category_rel")
    filter_horizontal = ("tags",)
    inlines = [CommentInline]


# Dashboard widgetlar
admin.add_widget(CountWidget(
    title="Foydalanuvchilar",
    model=User,
    session_factory=async_session,
    icon="bi-people",
    color="primary",
    order=1,
))

admin.add_widget(CountWidget(
    title="Mahsulotlar",
    model=Product,
    session_factory=async_session,
    icon="bi-box-seam",
    color="success",
    order=2,
))

admin.add_widget(CountWidget(
    title="Maqolalar",
    model=Article,
    session_factory=async_session,
    icon="bi-newspaper",
    color="warning",
    order=3,
))

admin.add_widget(CountWidget(
    title="Kategoriyalar",
    model=Category,
    session_factory=async_session,
    icon="bi-tags",
    color="info",
    order=4,
))

admin.add_widget(ChartWidget(
    title="Oylik statistika",
    chart_type="bar",
    icon="bi-bar-chart",
    color="info",
    labels=["Yan", "Fev", "Mar", "Apr", "May", "Iyun"],
    data=[12, 19, 8, 15, 22, 30],
    order=5,
))


@app.get("/")
async def root():
    return {"message": "FastAdmin Example. Admin panel: /admin"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("example.app:app", host="0.0.0.0", port=8000, reload=True)
