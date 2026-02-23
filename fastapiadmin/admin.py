import json
from pathlib import Path
from typing import Any, Callable, Optional, Type
from urllib.parse import unquote

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.responses import RedirectResponse, Response, JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy import select, inspect as sa_inspect

from fastapiadmin.models import ModelAdmin
from fastapiadmin.auth import AuthBackend
from fastapiadmin.dashboard import DashboardWidget
from fastapiadmin.routes import list_view, create_view, edit_view, delete_view, bulk_action_view, list_editable_save_view, popup_create_view
from fastapiadmin.history import AdminLogBase, AdminLogEntry, get_object_history

PACKAGE_DIR = Path(__file__).parent


class AdminSite:
    def __init__(
        self,
        app: FastAPI,
        session_factory: async_sessionmaker[AsyncSession],
        auth: AuthBackend,
        prefix: str = "/admin",
        site_title: str = "FastAdmin",
        upload_dir: str = "uploads",
    ):
        self.app = app
        self.session_factory = session_factory
        self.auth = auth
        self.prefix = prefix.rstrip("/")
        self.site_title = site_title
        self.upload_dir = upload_dir

        self._model_admins: dict[str, ModelAdmin] = {}
        self._table_to_model: dict[str, str] = {}  # table_name -> model_name mapping
        self._widgets: list[DashboardWidget] = []
        self._log_table_created = False

        # Templates va static fayllar
        self.templates = Jinja2Templates(directory=str(PACKAGE_DIR / "templates"))
        self.templates.env.globals["site_title"] = site_title
        self.templates.env.globals["admin_prefix"] = self.prefix
        self.templates.env.globals["get_nav_items"] = self._get_nav_items

        # Jinja2 filterlar
        self.templates.env.filters["urldecode"] = lambda s: unquote(str(s))
        self.templates.env.filters["fromjson"] = lambda s: json.loads(s) if s else {}

        # CSRF token global funksiya
        def csrf_token_func(request: Request) -> str:
            token = request.cookies.get("admin_token", "anonymous")
            return self.auth.generate_csrf_token(token)

        self.templates.env.globals["csrf_token"] = csrf_token_func

        # Current user global funksiya
        def get_current_user_func(request: Request):
            return self.auth.get_current_user(request)

        self.templates.env.globals["get_current_user"] = get_current_user_func
        self.templates.env.globals["table_to_model"] = self._table_to_model

        app.mount(
            f"{self.prefix}/static",
            StaticFiles(directory=str(PACKAGE_DIR / "static")),
            name="admin_static",
        )

        self._register_routes()
        self._register_custom_site_routes()

    def get_urls(self) -> list[dict]:
        """Global custom admin pages.
        Return a list of dicts: {"path": "reports/", "method": ["GET"], "handler": async_func, "name": "reports"}
        Handler receives: (request, session, templates, admin_prefix)
        """
        return []

    def _register_custom_site_routes(self) -> None:
        """Register global custom admin routes from get_urls()."""
        for url_conf in self.get_urls():
            path = url_conf["path"].strip("/")
            methods = url_conf.get("method", ["GET"])
            handler = url_conf["handler"]
            route_name = url_conf.get("name", path.replace("/", "_"))
            prefix = self.prefix

            @self.app.api_route(
                f"{prefix}/{path}",
                methods=methods,
                name=f"admin_custom_{route_name}",
            )
            async def custom_route(request: Request, _handler=handler):
                redirect = self.auth.login_required(request, prefix)
                if redirect:
                    return redirect
                if request.method == "POST":
                    form = await request.form()
                    if not self._validate_csrf(request, form):
                        return Response("CSRF token noto'g'ri", status_code=403)
                async with self.session_factory() as session:
                    return await _handler(
                        request, session, self.templates, prefix
                    )

    def register(self, model_admin_class: Type[ModelAdmin]) -> Type[ModelAdmin]:
        """ModelAdmin ni ro'yxatdan o'tkazish (dekorator sifatida ham ishlatiladi)."""
        instance = model_admin_class()
        name = instance.model.__name__.lower()
        self._model_admins[name] = instance
        # Table name -> model name mapping (popup uchun)
        table_name = getattr(instance.model, "__tablename__", name)
        self._table_to_model[table_name] = name
        self._register_model_routes(name, instance)
        return model_admin_class

    def add_widget(self, widget: DashboardWidget) -> None:
        self._widgets.append(widget)

    def _get_nav_items(self, user=None) -> list[dict[str, str]]:
        items = []
        for name, ma in self._model_admins.items():
            if user and not user.is_superuser:
                if not self.auth.has_permission(user, name, "view"):
                    continue
            items.append({
                "name": name,
                "label": ma.get_label(),
                "icon": ma.icon,
                "url": f"{self.prefix}/{name}",
            })
        return items

    def _validate_csrf(self, request: Request, form_data) -> bool:
        """CSRF tokenni tekshirish."""
        token = form_data.get("_csrf_token", "")
        session_id = request.cookies.get("admin_token", "anonymous")
        return self.auth.validate_csrf_token(str(token), session_id)

    def _register_routes(self) -> None:
        prefix = self.prefix

        @self.app.get(f"{prefix}/login")
        async def login_page(request: Request):
            return self.templates.TemplateResponse("login.html", {
                "request": request,
                "error": None,
            })

        @self.app.post(f"{prefix}/login")
        async def login_action(request: Request):
            form = await request.form()
            username = form.get("username", "")
            password = form.get("password", "")
            user = self.auth.authenticate(str(username), str(password))
            if user:
                token = self.auth.create_token(user.username)
                response = RedirectResponse(url=f"{prefix}/", status_code=302)
                response.set_cookie("admin_token", token, httponly=True, samesite="lax")
                return response
            return self.templates.TemplateResponse("login.html", {
                "request": request,
                "error": "Login yoki parol noto'g'ri",
            })

        @self.app.get(f"{prefix}/logout")
        async def logout(request: Request):
            response = RedirectResponse(url=f"{prefix}/login", status_code=302)
            response.delete_cookie("admin_token")
            return response

        @self.app.get(f"{prefix}/")
        @self.app.get(prefix)
        async def dashboard(request: Request):
            redirect = self.auth.login_required(request, prefix)
            if redirect:
                return redirect

            user = self.auth.get_current_user(request)
            widget_data = []
            for w in sorted(self._widgets, key=lambda x: x.order):
                value = await w.get_value()
                widget_data.append({"widget": w, "value": value})

            return self.templates.TemplateResponse("dashboard.html", {
                "request": request,
                "widgets": widget_data,
                "nav_items": self._get_nav_items(user),
                "user": user,
            })

    def _register_model_routes(self, name: str, model_admin: ModelAdmin) -> None:
        prefix = self.prefix

        # Custom URLs (OLDIN ro'yxatga olish)
        for url_conf in model_admin.get_urls():
            path = url_conf["path"].strip("/")
            methods = url_conf.get("method", ["GET"])
            handler = url_conf["handler"]
            route_name = url_conf.get("name", path.replace("/", "_"))

            @self.app.api_route(
                f"{prefix}/{name}/{path}",
                methods=methods,
                name=f"admin_{name}_{route_name}",
            )
            async def custom_model_route(
                request: Request, _handler=handler, _name=name, _ma=model_admin
            ):
                redirect = self.auth.login_required(request, prefix)
                if redirect:
                    return redirect
                user = self.auth.get_current_user(request)
                if user and not self.auth.has_permission(user, _name, "view"):
                    return Response("Ruxsat yo'q", status_code=403)
                if request.method == "POST":
                    form = await request.form()
                    if not self._validate_csrf(request, form):
                        return Response("CSRF token noto'g'ri", status_code=403)
                async with self.session_factory() as session:
                    return await _handler(
                        request, session, self.templates, prefix, _ma
                    )

        @self.app.api_route(f"{prefix}/{name}", methods=["GET"], name=f"admin_{name}_list")
        async def model_list(request: Request, _name=name, _ma=model_admin):
            redirect = self.auth.login_required(request, prefix)
            if redirect:
                return redirect
            user = self.auth.get_current_user(request)
            if user and not self.auth.has_permission(user, _name, "view"):
                return Response("Ruxsat yo'q", status_code=403)
            permissions = _ma.get_permissions(user, self.auth, _name)
            async with self.session_factory() as session:
                response = await list_view(request, _ma, session, self.templates, prefix, permissions=permissions, user=user, auth_backend=self.auth)
                return response

        @self.app.api_route(f"{prefix}/{name}/create", methods=["GET", "POST"], name=f"admin_{name}_create")
        async def model_create(request: Request, _name=name, _ma=model_admin):
            redirect = self.auth.login_required(request, prefix)
            if redirect:
                return redirect
            user = self.auth.get_current_user(request)
            if not _ma.can_create or (user and not self.auth.has_permission(user, _name, "create")):
                return RedirectResponse(url=f"{prefix}/{_name}", status_code=302)
            if request.method == "POST":
                form = await request.form()
                if not self._validate_csrf(request, form):
                    return Response("CSRF token noto'g'ri", status_code=403)
            async with self.session_factory() as session:
                response = await create_view(request, _ma, session, self.templates, prefix, self.upload_dir, auth_backend=self.auth)
                return response

        @self.app.api_route(f"{prefix}/{name}/{{pk}}/edit", methods=["GET", "POST"], name=f"admin_{name}_edit")
        async def model_edit(request: Request, pk: str, _name=name, _ma=model_admin):
            redirect = self.auth.login_required(request, prefix)
            if redirect:
                return redirect
            user = self.auth.get_current_user(request)
            if not _ma.can_edit or (user and not self.auth.has_permission(user, _name, "edit")):
                return RedirectResponse(url=f"{prefix}/{_name}", status_code=302)
            if request.method == "POST":
                form = await request.form()
                if not self._validate_csrf(request, form):
                    return Response("CSRF token noto'g'ri", status_code=403)
            async with self.session_factory() as session:
                response = await edit_view(request, _ma, session, self.templates, prefix, pk, self.upload_dir, auth_backend=self.auth, user=user)
                return response

        @self.app.api_route(f"{prefix}/{name}/{{pk}}/delete", methods=["GET", "POST"], name=f"admin_{name}_delete")
        async def model_delete(request: Request, pk: str, _name=name, _ma=model_admin):
            redirect = self.auth.login_required(request, prefix)
            if redirect:
                return redirect
            user = self.auth.get_current_user(request)
            if not _ma.can_delete or (user and not self.auth.has_permission(user, _name, "delete")):
                return RedirectResponse(url=f"{prefix}/{_name}", status_code=302)
            if request.method == "POST":
                form = await request.form()
                if not self._validate_csrf(request, form):
                    return Response("CSRF token noto'g'ri", status_code=403)
            async with self.session_factory() as session:
                response = await delete_view(request, _ma, session, self.templates, prefix, pk, auth_backend=self.auth, user=user)
                return response

        @self.app.api_route(f"{prefix}/{name}/action", methods=["POST"], name=f"admin_{name}_action")
        async def model_action(request: Request, _name=name, _ma=model_admin):
            redirect = self.auth.login_required(request, prefix)
            if redirect:
                return redirect
            form = await request.form()
            if not self._validate_csrf(request, form):
                return Response("CSRF token noto'g'ri", status_code=403)
            async with self.session_factory() as session:
                response = await bulk_action_view(request, _ma, session, self.templates, prefix, form)
                return response

        # History route
        @self.app.api_route(f"{prefix}/{name}/{{pk}}/history", methods=["GET"], name=f"admin_{name}_history")
        async def model_history(request: Request, pk: str, _name=name, _ma=model_admin):
            redirect = self.auth.login_required(request, prefix)
            if redirect:
                return redirect
            user = self.auth.get_current_user(request)
            async with self.session_factory() as session:
                # Log table yaratish (bir marta)
                if not self._log_table_created:
                    bind = session.get_bind()
                    async with bind.begin() as conn:
                        await conn.run_sync(AdminLogBase.metadata.create_all)
                    self._log_table_created = True

                entries = await get_object_history(session, _name, pk)
                # Object repr olish
                pk_col = getattr(_ma.model, _ma.get_pk_name())
                obj = (await session.execute(
                    select(_ma.model).where(pk_col == pk)
                )).scalar_one_or_none()
                object_repr = str(pk)
                if obj:
                    object_repr = (
                        getattr(obj, "name", None)
                        or getattr(obj, "title", None)
                        or getattr(obj, "username", None)
                        or str(pk)
                    )

                return self.templates.TemplateResponse("history.html", {
                    "request": request,
                    "model_name": _ma.get_label(),
                    "model_name_lower": _name,
                    "object_id": pk,
                    "object_repr": object_repr,
                    "history_entries": entries,
                    "admin_prefix": prefix,
                })

        # Autocomplete API endpoint
        @self.app.api_route(f"{prefix}/{name}/autocomplete", methods=["GET"], name=f"admin_{name}_autocomplete")
        async def model_autocomplete(request: Request, _name=name, _ma=model_admin):
            redirect = self.auth.login_required(request, prefix)
            if redirect:
                return JSONResponse({"results": []})
            term = request.query_params.get("term", "")
            field = request.query_params.get("field", "")
            if not term or not field:
                return JSONResponse({"results": []})
            async with self.session_factory() as session:
                # FK field uchun — related model dan qidirish
                fi = _ma.get_field_info(field)
                if fi.get("is_fk"):
                    related_table = fi.get("related_table", "")
                    # Related model ni topish
                    related_ma = None
                    for rname, rma in self._model_admins.items():
                        if rma.model.__tablename__ == related_table:
                            related_ma = rma
                            break
                    if related_ma and related_ma.search_fields:
                        from fastapiadmin.filters import apply_search
                        q = select(related_ma.model)
                        q = apply_search(q, related_ma.model, list(related_ma.search_fields), term)
                        q = q.limit(20)
                        result = await session.execute(q)
                        items = result.scalars().all()
                        pk_name = related_ma.get_pk_name()
                        results = []
                        for item in items:
                            pk_val = getattr(item, pk_name)
                            label = (
                                getattr(item, "name", None)
                                or getattr(item, "title", None)
                                or getattr(item, "username", None)
                                or str(pk_val)
                            )
                            results.append({"value": pk_val, "label": f"{label} (#{pk_val})"})
                        return JSONResponse({"results": results})
                return JSONResponse({"results": []})

        # Popup create route
        @self.app.api_route(f"{prefix}/{name}/popup-create", methods=["GET", "POST"], name=f"admin_{name}_popup_create")
        async def model_popup_create(request: Request, _name=name, _ma=model_admin):
            redirect = self.auth.login_required(request, prefix)
            if redirect:
                return redirect
            user = self.auth.get_current_user(request)
            if not _ma.can_create or (user and not self.auth.has_permission(user, _name, "create")):
                return Response("Ruxsat yo'q", status_code=403)
            if request.method == "POST":
                form = await request.form()
                if not self._validate_csrf(request, form):
                    return Response("CSRF token noto'g'ri", status_code=403)
            async with self.session_factory() as session:
                return await popup_create_view(request, _ma, session, self.templates, prefix, self.upload_dir)

        # List editable save route
        @self.app.api_route(f"{prefix}/{name}/list-save", methods=["POST"], name=f"admin_{name}_list_save")
        async def model_list_save(request: Request, _name=name, _ma=model_admin):
            redirect = self.auth.login_required(request, prefix)
            if redirect:
                return redirect
            user = self.auth.get_current_user(request)
            if not _ma.can_edit or (user and not self.auth.has_permission(user, _name, "edit")):
                return RedirectResponse(url=f"{prefix}/{_name}", status_code=302)
            form = await request.form()
            if not self._validate_csrf(request, form):
                return Response("CSRF token noto'g'ri", status_code=403)
            async with self.session_factory() as session:
                response = await list_editable_save_view(request, _ma, session, self.templates, prefix)
                return response
