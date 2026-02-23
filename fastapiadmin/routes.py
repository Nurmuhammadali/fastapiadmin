import json
from typing import Any
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from sqlalchemy import select, func, delete as sa_delete, inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from fastapiadmin.models import ModelAdmin
from fastapiadmin.filters import apply_search, apply_filters, apply_ordering, apply_date_hierarchy, get_date_hierarchy_choices, SimpleListFilter
from fastapiadmin.export import export_csv, export_excel
from fastapiadmin.upload import save_upload
from fastapiadmin.history import AdminLogBase, log_action, compute_changes


_log_table_ready = False


async def _ensure_log_table(session: AsyncSession) -> None:
    """Log table mavjudligini tekshirish va yaratish."""
    global _log_table_ready
    if _log_table_ready:
        return
    try:
        bind = session.get_bind()
        async with bind.begin() as conn:
            await conn.run_sync(AdminLogBase.metadata.create_all)
        _log_table_ready = True
    except Exception:
        _log_table_ready = False


def _get_username(request: Request, auth_backend=None) -> str:
    """Request dan foydalanuvchi nomini olish."""
    if auth_backend:
        user = auth_backend.get_current_user(request)
        if user:
            return user.username
    return "unknown"


def set_flash(response: Response, level: str, message: str) -> Response:
    """Cookie-based flash message qo'shish."""
    data = json.dumps({"level": level, "message": message})
    response.set_cookie("_flash", data, max_age=5, path="/", httponly=False, samesite="lax")
    return response


async def _get_m2m_choices(session: AsyncSession, m2m_info: dict) -> list[dict]:
    """M2M field uchun barcha variantlarni olish."""
    related_model = m2m_info["related_model"]
    related_pk = m2m_info["related_pk"]
    result = await session.execute(select(related_model))
    items = result.scalars().all()
    choices = []
    for item in items:
        pk_val = getattr(item, related_pk)
        label = (
            getattr(item, "name", None)
            or getattr(item, "title", None)
            or getattr(item, "username", None)
            or str(item)
        )
        choices.append({"value": pk_val, "label": label})
    return choices


async def _get_fk_choices(session: AsyncSession, field_info: dict, all_models: dict = None) -> list[dict]:
    """FK field uchun related model choices olish."""
    if not field_info.get("is_fk"):
        return []
    related_table = field_info.get("related_table", "")
    related_column = field_info.get("related_column", "id")
    if not related_table:
        return []

    from sqlalchemy import MetaData, Table
    # Metadata reflection orqali xavfsiz query (raw SQL injection oldini olish)
    metadata = MetaData()
    await session.run_sync(lambda sync_session: metadata.reflect(
        sync_session.get_bind(), only=[related_table]
    ))
    table = metadata.tables.get(related_table)
    if table is None:
        return []
    result = await session.execute(select(table))
    rows = result.mappings().all()
    choices = []
    for row in rows:
        row_dict = dict(row)
        pk_val = row_dict.get(related_column, row_dict.get("id", ""))
        # Label uchun name, title, username yoki birinchi string column
        label = (
            row_dict.get("name")
            or row_dict.get("title")
            or row_dict.get("username")
            or str(pk_val)
        )
        choices.append({"value": pk_val, "label": f"{label} (#{pk_val})"})
    return choices


async def list_view(
    request: Request,
    model_admin: ModelAdmin,
    session: AsyncSession,
    templates: Any,
    admin_prefix: str,
    permissions: dict = None,
    user=None,
    auth_backend=None,
) -> Response:
    model = model_admin.model
    pk_name = model_admin.get_pk_name()
    display_fields = model_admin.get_list_display()
    link_fields = model_admin.get_list_display_links()

    # Parametrlar
    try:
        page = max(1, int(request.query_params.get("page", 1)))
    except (ValueError, TypeError):
        page = 1
    per_page = model_admin.list_per_page
    show_all = request.query_params.get("show_all") == "1"
    search = request.query_params.get("search", "")
    order_by = request.query_params.get("order_by", model_admin.ordering)
    order_dir = request.query_params.get("order_dir", model_admin.ordering_dir)

    # Filtrlar — str va SimpleListFilter ni ajratish
    filter_params = {}
    str_filters = []
    custom_filters = []
    for f in model_admin.list_filter:
        if isinstance(f, str):
            str_filters.append(f)
            val = request.query_params.get(f)
            if val:
                filter_params[f] = val
        else:
            # SimpleListFilter subclass yoki instansiya
            if isinstance(f, type) and issubclass(f, SimpleListFilter):
                inst = f()
            elif isinstance(f, SimpleListFilter):
                inst = f
            else:
                continue
            val = request.query_params.get(inst.parameter_name)
            if val:
                inst.set_value(val)
            custom_filters.append(inst)

    # Query — get_queryset hook
    query = await model_admin.get_queryset(request, session)

    # Select related (joinedload) va Prefetch related (selectinload)
    for rel_name in model_admin.list_select_related:
        rel_attr = getattr(model, rel_name, None)
        if rel_attr is not None:
            query = query.options(joinedload(rel_attr))
    for rel_name in model_admin.list_prefetch_related:
        rel_attr = getattr(model, rel_name, None)
        if rel_attr is not None:
            query = query.options(selectinload(rel_attr))

    query = apply_search(query, model, list(model_admin.search_fields), search)
    query = apply_filters(query, model, filter_params)

    # Custom SimpleListFilter larni qo'llash
    for cf in custom_filters:
        val = cf.value()
        if val is not None:
            query = cf.queryset(request, query, val)

    # Date hierarchy
    date_hierarchy_data = None
    if model_admin.date_hierarchy:
        dh_params = {
            "dh_year": request.query_params.get("dh_year"),
            "dh_month": request.query_params.get("dh_month"),
            "dh_day": request.query_params.get("dh_day"),
        }
        query = apply_date_hierarchy(query, model, model_admin.date_hierarchy, dh_params)
        date_hierarchy_data = await get_date_hierarchy_choices(
            session, model, model_admin.date_hierarchy, query, dh_params
        )

    # sortable_by tekshirish
    if order_by and model_admin.sortable_by is not None:
        if order_by not in model_admin.sortable_by:
            order_by = model_admin.ordering
    query = apply_ordering(query, model, order_by, order_dir)

    # Umumiy son (filtrlanganlar soni)
    count_q = select(func.count()).select_from(query.subquery())
    total = (await session.execute(count_q)).scalar() or 0
    total_pages = max(1, (total + per_page - 1) // per_page)

    # Filtrlanmagan umumiy son
    full_result_count = None
    if model_admin.show_full_result_count and (search or filter_params):
        base_q = await model_admin.get_queryset(request, session)
        full_count_q = select(func.count()).select_from(base_q.subquery())
        full_result_count = (await session.execute(full_count_q)).scalar() or 0

    # Sahifalash
    can_show_all = total <= model_admin.list_max_show_all
    if show_all and can_show_all:
        result = await session.execute(query)
        items = result.unique().scalars().all()
        total_pages = 1
    else:
        show_all = False
        offset = (page - 1) * per_page
        query = query.offset(offset).limit(per_page)
        result = await session.execute(query)
        items = result.unique().scalars().all()

    # Eksport
    export_format = request.query_params.get("export")
    if export_format in ("csv", "excel"):
        all_q = await model_admin.get_queryset(request, session)
        all_q = apply_search(all_q, model, list(model_admin.search_fields), search)
        all_q = apply_filters(all_q, model, filter_params)
        all_result = await session.execute(all_q)
        all_items = all_result.scalars().all()
        export_fields = model_admin.get_export_fields()
        rows = [{f: getattr(item, f, "") for f in export_fields} for item in all_items]
        filename = f"{model.__name__.lower()}"
        if export_format == "csv":
            return export_csv(rows, export_fields, f"{filename}.csv")
        return export_excel(rows, export_fields, f"{filename}.xlsx")

    # Filter uchun unique qiymatlar (faqat str filterlar)
    filter_options = {}
    for f in str_filters:
        col = getattr(model, f, None)
        if col is not None:
            fq = select(col).distinct()
            fr = await session.execute(fq)
            filter_options[f] = [row[0] for row in fr if row[0] is not None]

    # Custom filter data (SimpleListFilter)
    custom_filter_data = []
    for cf in custom_filters:
        choices = await cf.lookups(request, session)
        custom_filter_data.append({
            "title": cf.title,
            "parameter_name": cf.parameter_name,
            "choices": choices,
            "current_value": cf.value(),
        })

    # FK field'lar uchun related label cache
    fk_labels = {}
    for field in display_fields:
        if isinstance(field, str):
            fi = model_admin.get_field_info(field)
            if fi.get("is_fk"):
                choices = await _get_fk_choices(session, fi)
                fk_labels[field] = {c["value"]: c["label"] for c in choices}

    # Columns info (callable/method qo'llab-quvvatlash)
    columns = model_admin.get_columns_info()

    # List editable field'lar
    list_editable = model_admin.get_list_editable()

    # M2M field nomlarini olish (list_display da bo'lsa)
    m2m_field_names = {m2m["name"] for m2m in model_admin.get_m2m_fields()}

    rows = []
    for item in items:
        pk_value = getattr(item, pk_name)
        row = {"_pk": pk_value, "_obj": item}
        for col_info in columns:
            entry_key = col_info["key"]
            # list_display dagi asl entry ni topish
            original_entry = None
            for ld_entry in (model_admin.list_display or tuple()):
                if callable(ld_entry) and not isinstance(ld_entry, str):
                    if ld_entry.__name__ == entry_key:
                        original_entry = ld_entry
                        break
                elif isinstance(ld_entry, str) and ld_entry == entry_key:
                    original_entry = ld_entry
                    break

            if original_entry is not None:
                val = model_admin.resolve_list_display_value(original_entry, item)
            else:
                val = getattr(item, entry_key, "")

            # M2M field bo'lsa vergul bilan ko'rsatish
            if entry_key in m2m_field_names and isinstance(val, (list, set)):
                val = ", ".join(
                    getattr(v, "name", None) or getattr(v, "title", None) or str(v)
                    for v in val
                )

            if entry_key in fk_labels and val in fk_labels[entry_key]:
                val = fk_labels[entry_key][val]
            row[entry_key] = val
        # Row-level permissions
        row["_can_edit"] = model_admin.has_change_permission(request, user, item, auth_backend=auth_backend)
        row["_can_delete"] = model_admin.has_delete_permission(request, user, item, auth_backend=auth_backend)
        rows.append(row)

    if permissions is None:
        permissions = {"can_view": True, "can_create": model_admin.can_create, "can_edit": model_admin.can_edit, "can_delete": model_admin.can_delete}

    return templates.TemplateResponse("list.html", {
        "request": request,
        "model_admin": model_admin,
        "model_name": model_admin.get_label(),
        "fields": display_fields,
        "link_fields": link_fields,
        "rows": rows,
        "columns": columns,
        "page": page,
        "total_pages": total_pages,
        "total": total,
        "search": search,
        "order_by": order_by,
        "order_dir": order_dir,
        "filter_params": filter_params,
        "filter_options": filter_options,
        "admin_prefix": admin_prefix,
        "pk_name": pk_name,
        "actions": model_admin.get_actions(),
        "permissions": permissions,
        "date_hierarchy_data": date_hierarchy_data,
        "list_editable": list_editable,
        "full_result_count": full_result_count,
        "show_all": show_all,
        "can_show_all": can_show_all,
        "custom_filter_data": custom_filter_data,
    })


async def create_view(
    request: Request,
    model_admin: ModelAdmin,
    session: AsyncSession,
    templates: Any,
    admin_prefix: str,
    upload_dir: str = "uploads",
    auth_backend=None,
) -> Response:
    model = model_admin.model
    form_fields = model_admin.get_form_fields()
    fields_info = [model_admin.get_field_info(f) for f in form_fields]
    errors = {}

    # FK choices olish
    fk_choices = {}
    for fi in fields_info:
        if fi.get("is_fk"):
            fk_choices[fi["name"]] = await _get_fk_choices(session, fi)

    # Inline ma'lumotlarni tayyorlash
    inlines_data = []
    for inline_cls in model_admin.inlines:
        inline = inline_cls()
        inline_mapper = sa_inspect(inline.model)
        inline_fields = list(inline.fields) if inline.fields else [
            c.key for c in inline_mapper.columns
            if c.key not in {inline_mapper.primary_key[0].key, inline.fk_field}
        ]
        inlines_data.append({
            "inline": inline,
            "fields": inline_fields,
            "items": [],
            "extra": inline.extra,
            "model_name": inline.model.__name__,
            "pk_name": inline_mapper.primary_key[0].key,
        })

    # Fieldsets tayyorlash
    fieldsets_data = model_admin.get_fieldsets()

    # M2M choices olish
    m2m_fields = model_admin.get_m2m_fields()
    m2m_choices = {}
    for m2m in m2m_fields:
        m2m_choices[m2m["name"]] = await _get_m2m_choices(session, m2m)

    if request.method == "POST":
        form = await request.form()
        data = {}
        for f_info in fields_info:
            fname = f_info["name"]
            if f_info["readonly"]:
                continue
            if f_info["is_file"]:
                file = form.get(fname)
                if file and hasattr(file, "filename") and file.filename:
                    path = await save_upload(file, model_admin.file_fields[fname], upload_dir)
                    data[fname] = path
            else:
                value = form.get(fname, "")
                if not value and f_info["type"] in ("datetime", "date"):
                    continue
                ftype = f_info["type"]
                if ftype == "foreign_key":
                    ftype = "integer"
                data[fname] = _cast_value(value, ftype, f_info["nullable"])

        # Validatsiya
        validation_errors = model_admin.validate(data)
        if validation_errors:
            errors.update(validation_errors)
        else:
            try:
                obj = model(**data)
                session.add(obj)
                await session.flush()

                # M2M ma'lumotlarni saqlash
                for m2m in m2m_fields:
                    selected_ids = form.getlist(f"m2m_{m2m['name']}")
                    if selected_ids:
                        related_model = m2m["related_model"]
                        related_pk_name = m2m["related_pk"]
                        related_pk_col = getattr(related_model, related_pk_name)
                        related_objs = (await session.execute(
                            select(related_model).where(related_pk_col.in_(selected_ids))
                        )).scalars().all()
                        setattr(obj, m2m["name"], related_objs)

                # save_model hook
                await model_admin.save_model(request, obj, session, is_create=True)

                # Inline ma'lumotlarni saqlash
                for inline_cls in model_admin.inlines:
                    inline = inline_cls()
                    await _save_inlines(form, inline, session, getattr(obj, model_admin.get_pk_name()))

                # save_related hook
                await model_admin.save_related(request, obj, session)

                await session.commit()

                # Audit log (alohida session da)
                try:
                    await _ensure_log_table(session)
                    if _log_table_ready:
                        pk_val_log = getattr(obj, model_admin.get_pk_name())
                        obj_repr = getattr(obj, "name", None) or getattr(obj, "title", None) or str(pk_val_log)
                        await log_action(session, _get_username(request, auth_backend), model.__name__.lower(), str(pk_val_log), "create", changes=data, object_repr=str(obj_repr))
                        await session.commit()
                except Exception:
                    pass

                # Save action
                save_action = form.get("_save_action", "save")
                model_name_lower = model.__name__.lower()
                pk_value = getattr(obj, model_admin.get_pk_name())

                if save_action == "save_and_add":
                    redirect_url = f"{admin_prefix}/{model_name_lower}/create"
                elif save_action == "save_and_continue":
                    redirect_url = f"{admin_prefix}/{model_name_lower}/{pk_value}/edit"
                else:
                    redirect_url = f"{admin_prefix}/{model_name_lower}"

                response = RedirectResponse(url=redirect_url, status_code=302)
                set_flash(response, "success", f"{model_admin.get_label()} muvaffaqiyatli yaratildi.")
                return response
            except Exception as e:
                errors["__all__"] = str(e)
                await session.rollback()

    return templates.TemplateResponse("form.html", {
        "request": request,
        "model_admin": model_admin,
        "model_name": model_admin.get_label(),
        "fields_info": fields_info,
        "values": {},
        "errors": errors,
        "is_edit": False,
        "admin_prefix": admin_prefix,
        "fk_choices": fk_choices,
        "inlines_data": inlines_data,
        "fieldsets_data": fieldsets_data,
        "prepopulated_fields": model_admin.prepopulated_fields,
        "m2m_fields": m2m_fields,
        "m2m_choices": m2m_choices,
        "m2m_selected": {},
    })


async def edit_view(
    request: Request,
    model_admin: ModelAdmin,
    session: AsyncSession,
    templates: Any,
    admin_prefix: str,
    pk_value: Any,
    upload_dir: str = "uploads",
    auth_backend=None,
    user=None,
) -> Response:
    model = model_admin.model
    pk_name = model_admin.get_pk_name()
    form_fields = model_admin.get_form_fields()
    fields_info = [model_admin.get_field_info(f) for f in form_fields]
    errors = {}

    pk_col = getattr(model, pk_name)
    query = await model_admin.get_queryset(request, session)
    obj = (await session.execute(query.where(pk_col == pk_value))).scalar_one_or_none()
    if not obj:
        return RedirectResponse(url=f"{admin_prefix}/{model.__name__.lower()}", status_code=302)

    # Object-level permission check
    if not model_admin.has_change_permission(request, user, obj, auth_backend=auth_backend):
        return Response("Ruxsat yo'q", status_code=403)

    # FK choices olish
    fk_choices = {}
    for fi in fields_info:
        if fi.get("is_fk"):
            fk_choices[fi["name"]] = await _get_fk_choices(session, fi)

    # Inline ma'lumotlarni tayyorlash
    inlines_data = []
    for inline_cls in model_admin.inlines:
        inline = inline_cls()
        inline_mapper = sa_inspect(inline.model)
        inline_pk = inline_mapper.primary_key[0].key
        inline_fields = list(inline.fields) if inline.fields else [
            c.key for c in inline_mapper.columns
            if c.key not in {inline_pk, inline.fk_field}
        ]
        # Mavjud inline yozuvlarni olish
        fk_col = getattr(inline.model, inline.fk_field)
        inline_items = (await session.execute(
            select(inline.model).where(fk_col == pk_value)
        )).scalars().all()
        inlines_data.append({
            "inline": inline,
            "fields": inline_fields,
            "items": inline_items,
            "extra": inline.extra,
            "model_name": inline.model.__name__,
            "pk_name": inline_pk,
        })

    # Fieldsets tayyorlash
    fieldsets_data = model_admin.get_fieldsets()

    # M2M choices va tanlangan qiymatlar
    m2m_fields = model_admin.get_m2m_fields()
    m2m_choices = {}
    m2m_selected = {}
    for m2m in m2m_fields:
        m2m_choices[m2m["name"]] = await _get_m2m_choices(session, m2m)
        # M2M relationship ni yuklash
        rel_attr = getattr(model, m2m["name"], None)
        if rel_attr is not None:
            m2m_query = select(model).where(pk_col == pk_value).options(selectinload(rel_attr))
            m2m_obj = (await session.execute(m2m_query)).unique().scalar_one_or_none()
            if m2m_obj:
                related_items = getattr(m2m_obj, m2m["name"], [])
                m2m_selected[m2m["name"]] = [
                    getattr(item, m2m["related_pk"]) for item in related_items
                ]

    if request.method == "POST":
        form = await request.form()

        # Eski qiymatlarni saqlash (audit log uchun)
        old_data = {f: getattr(obj, f, None) for f in form_fields}

        for f_info in fields_info:
            fname = f_info["name"]
            if f_info["readonly"]:
                continue
            if f_info["is_file"]:
                file = form.get(fname)
                if file and hasattr(file, "filename") and file.filename:
                    path = await save_upload(file, model_admin.file_fields[fname], upload_dir)
                    setattr(obj, fname, path)
            else:
                value = form.get(fname, "")
                if not value and f_info["type"] in ("datetime", "date"):
                    continue
                ftype = f_info["type"]
                if ftype == "foreign_key":
                    ftype = "integer"
                setattr(obj, fname, _cast_value(value, ftype, f_info["nullable"]))

        # Validatsiya
        save_action = form.get("_save_action", "save")
        is_save_as_new = save_action == "save_as_new" and model_admin.save_as

        if is_save_as_new:
            # Yangi ob'ekt yaratish (PK siz)
            new_data = {}
            for f_info in fields_info:
                fname = f_info["name"]
                if f_info["readonly"]:
                    continue
                if f_info["is_file"]:
                    file = form.get(fname)
                    if file and hasattr(file, "filename") and file.filename:
                        path = await save_upload(file, model_admin.file_fields[fname], upload_dir)
                        new_data[fname] = path
                    elif getattr(obj, fname, None):
                        new_data[fname] = getattr(obj, fname)
                else:
                    value = form.get(fname, "")
                    if not value and f_info["type"] in ("datetime", "date"):
                        continue
                    ftype = f_info["type"]
                    if ftype == "foreign_key":
                        ftype = "integer"
                    new_data[fname] = _cast_value(value, ftype, f_info["nullable"])

            validation_errors = model_admin.validate(new_data)
            if validation_errors:
                errors.update(validation_errors)
            else:
                try:
                    new_obj = model(**new_data)
                    session.add(new_obj)
                    await session.flush()
                    await model_admin.save_model(request, new_obj, session, is_create=True)
                    await session.commit()

                    new_pk = getattr(new_obj, pk_name)
                    model_name_lower = model.__name__.lower()
                    if model_admin.save_as_continue:
                        redirect_url = f"{admin_prefix}/{model_name_lower}/{new_pk}/edit"
                    else:
                        redirect_url = f"{admin_prefix}/{model_name_lower}"

                    response = RedirectResponse(url=redirect_url, status_code=302)
                    set_flash(response, "success", f"{model_admin.get_label()} yangi sifatida saqlandi.")
                    return response
                except Exception as e:
                    errors["__all__"] = str(e)
                    await session.rollback()
        else:
            check_data = {f: getattr(obj, f) for f in form_fields if f not in model_admin.readonly_fields}
            validation_errors = model_admin.validate(check_data)
            if validation_errors:
                errors.update(validation_errors)
            else:
                try:
                    # M2M ma'lumotlarni yangilash
                    for m2m in m2m_fields:
                        selected_ids = form.getlist(f"m2m_{m2m['name']}")
                        related_model = m2m["related_model"]
                        related_pk_name = m2m["related_pk"]
                        related_pk_col = getattr(related_model, related_pk_name)
                        if selected_ids:
                            related_objs = (await session.execute(
                                select(related_model).where(related_pk_col.in_(selected_ids))
                            )).scalars().all()
                        else:
                            related_objs = []
                        setattr(obj, m2m["name"], related_objs)

                    # save_model hook
                    await model_admin.save_model(request, obj, session, is_create=False)

                    # Inline ma'lumotlarni saqlash
                    for inline_cls in model_admin.inlines:
                        inline = inline_cls()
                        await _save_inlines(form, inline, session, pk_value)

                    # save_related hook
                    await model_admin.save_related(request, obj, session)

                    await session.commit()

                    # Audit log — edit (alohida commit)
                    try:
                        await _ensure_log_table(session)
                        if _log_table_ready:
                            new_data = {f: getattr(obj, f, None) for f in form_fields}
                            changes = compute_changes(old_data, new_data)
                            if changes:
                                obj_repr = getattr(obj, "name", None) or getattr(obj, "title", None) or str(pk_value)
                                await log_action(session, _get_username(request, auth_backend), model.__name__.lower(), str(pk_value), "edit", changes=changes, object_repr=str(obj_repr))
                                await session.commit()
                    except Exception:
                        pass

                    model_name_lower = model.__name__.lower()

                    if save_action == "save_and_add":
                        redirect_url = f"{admin_prefix}/{model_name_lower}/create"
                    elif save_action == "save_and_continue":
                        redirect_url = f"{admin_prefix}/{model_name_lower}/{pk_value}/edit"
                    else:
                        redirect_url = f"{admin_prefix}/{model_name_lower}"

                    response = RedirectResponse(url=redirect_url, status_code=302)
                    set_flash(response, "success", f"{model_admin.get_label()} muvaffaqiyatli yangilandi.")
                    return response
                except Exception as e:
                    errors["__all__"] = str(e)
                    await session.rollback()

    values = {f: getattr(obj, f, "") for f in form_fields}

    # View on site URL
    view_on_site_url = model_admin.get_view_on_site_url(obj) if obj else None

    return templates.TemplateResponse("form.html", {
        "request": request,
        "model_admin": model_admin,
        "model_name": model_admin.get_label(),
        "fields_info": fields_info,
        "values": values,
        "errors": errors,
        "is_edit": True,
        "pk_value": pk_value,
        "admin_prefix": admin_prefix,
        "fk_choices": fk_choices,
        "inlines_data": inlines_data,
        "fieldsets_data": fieldsets_data,
        "prepopulated_fields": model_admin.prepopulated_fields,
        "view_on_site_url": view_on_site_url,
        "m2m_fields": m2m_fields,
        "m2m_choices": m2m_choices,
        "m2m_selected": m2m_selected,
    })


async def delete_view(
    request: Request,
    model_admin: ModelAdmin,
    session: AsyncSession,
    templates: Any,
    admin_prefix: str,
    pk_value: Any,
    auth_backend=None,
    user=None,
) -> Response:
    model = model_admin.model
    pk_name = model_admin.get_pk_name()
    pk_col = getattr(model, pk_name)

    query = await model_admin.get_queryset(request, session)
    obj = (await session.execute(query.where(pk_col == pk_value))).scalar_one_or_none()
    if not obj:
        return RedirectResponse(url=f"{admin_prefix}/{model.__name__.lower()}", status_code=302)

    # Object-level permission check
    if not model_admin.has_delete_permission(request, user, obj, auth_backend=auth_backend):
        return Response("Ruxsat yo'q", status_code=403)

    if request.method == "POST":
        await session.delete(obj)
        await session.commit()

        # Audit log — delete (alohida commit)
        try:
            await _ensure_log_table(session)
            if _log_table_ready:
                obj_repr = getattr(obj, "name", None) or getattr(obj, "title", None) or str(pk_value)
                await log_action(session, _get_username(request, auth_backend), model.__name__.lower(), str(pk_value), "delete", object_repr=str(obj_repr))
                await session.commit()
        except Exception:
            pass
        response = RedirectResponse(
            url=f"{admin_prefix}/{model.__name__.lower()}",
            status_code=302,
        )
        set_flash(response, "success", f"{model_admin.get_label()} muvaffaqiyatli o'chirildi.")
        return response

    return templates.TemplateResponse("delete.html", {
        "request": request,
        "model_admin": model_admin,
        "model_name": model_admin.get_label(),
        "obj": obj,
        "pk_value": pk_value,
        "admin_prefix": admin_prefix,
    })


async def bulk_action_view(
    request: Request,
    model_admin: ModelAdmin,
    session: AsyncSession,
    templates: Any,
    admin_prefix: str,
    form_data: Any,
) -> Response:
    """Bulk action bajarish."""
    model = model_admin.model
    pk_name = model_admin.get_pk_name()
    action_name = str(form_data.get("action", ""))
    selected_ids = form_data.getlist("selected_ids")

    if not selected_ids or not action_name:
        return RedirectResponse(
            url=f"{admin_prefix}/{model.__name__.lower()}",
            status_code=302,
        )

    pk_col = getattr(model, pk_name)

    if action_name == "delete":
        # Default delete action
        for sid in selected_ids:
            obj = (await session.execute(select(model).where(pk_col == sid))).scalar_one_or_none()
            if obj:
                await session.delete(obj)
        await session.commit()
    else:
        # Custom action
        for act in model_admin.get_actions():
            if act["name"] == action_name and act.get("func"):
                await act["func"](session, model, selected_ids)
                break

    return RedirectResponse(
        url=f"{admin_prefix}/{model.__name__.lower()}",
        status_code=302,
    )


async def list_editable_save_view(
    request: Request,
    model_admin: ModelAdmin,
    session: AsyncSession,
    templates: Any,
    admin_prefix: str,
) -> Response:
    """List editable form dan kelgan ma'lumotlarni saqlash."""
    model = model_admin.model
    pk_name = model_admin.get_pk_name()
    pk_col = getattr(model, pk_name)
    editable_fields = model_admin.get_list_editable()
    model_name_lower = model.__name__.lower()

    form = await request.form()
    errors = []

    # Form dan barcha pk larni olish
    pk_list = form.getlist("_editable_pk")

    for pk_val in pk_list:
        obj = (await session.execute(select(model).where(pk_col == pk_val))).scalar_one_or_none()
        if not obj:
            continue

        for field in editable_fields:
            key = f"{field}_{pk_val}"
            value = form.get(key)
            if value is None:
                continue
            field_type = model_admin.get_column_type(field)
            if field_type == "foreign_key":
                field_type = "integer"
            fi = model_admin.get_field_info(field)
            try:
                casted = _cast_value(value, field_type, fi.get("nullable", True))
                setattr(obj, field, casted)
            except (ValueError, TypeError) as e:
                errors.append(f"{field} (#{pk_val}): {e}")

    if errors:
        await session.rollback()
        response = RedirectResponse(url=f"{admin_prefix}/{model_name_lower}", status_code=302)
        set_flash(response, "danger", "; ".join(errors))
        return response

    try:
        await session.commit()
        response = RedirectResponse(url=f"{admin_prefix}/{model_name_lower}", status_code=302)
        set_flash(response, "success", "O'zgarishlar muvaffaqiyatli saqlandi.")
        return response
    except Exception as e:
        await session.rollback()
        response = RedirectResponse(url=f"{admin_prefix}/{model_name_lower}", status_code=302)
        set_flash(response, "danger", str(e))
        return response


async def popup_create_view(
    request: Request,
    model_admin: ModelAdmin,
    session: AsyncSession,
    templates: Any,
    admin_prefix: str,
    upload_dir: str = "uploads",
) -> Response:
    """Popup window uchun soddalashtirilgan create view."""
    model = model_admin.model
    form_fields = model_admin.get_form_fields()
    fields_info = [model_admin.get_field_info(f) for f in form_fields]
    errors = {}

    # FK choices
    fk_choices = {}
    for fi in fields_info:
        if fi.get("is_fk"):
            fk_choices[fi["name"]] = await _get_fk_choices(session, fi)

    if request.method == "POST":
        form = await request.form()
        data = {}
        for f_info in fields_info:
            fname = f_info["name"]
            if f_info["readonly"]:
                continue
            if f_info["is_file"]:
                file = form.get(fname)
                if file and hasattr(file, "filename") and file.filename:
                    path = await save_upload(file, model_admin.file_fields[fname], upload_dir)
                    data[fname] = path
            else:
                value = form.get(fname, "")
                if not value and f_info["type"] in ("datetime", "date"):
                    continue
                ftype = f_info["type"]
                if ftype == "foreign_key":
                    ftype = "integer"
                data[fname] = _cast_value(value, ftype, f_info["nullable"])

        validation_errors = model_admin.validate(data)
        if validation_errors:
            errors.update(validation_errors)
        else:
            try:
                obj = model(**data)
                session.add(obj)
                await session.flush()
                await model_admin.save_model(request, obj, session, is_create=True)
                await session.commit()

                pk_name = model_admin.get_pk_name()
                pk_val = getattr(obj, pk_name)
                obj_label = (
                    getattr(obj, "name", None)
                    or getattr(obj, "title", None)
                    or getattr(obj, "username", None)
                    or str(pk_val)
                )

                return templates.TemplateResponse("popup_success.html", {
                    "request": request,
                    "model_name": model_admin.get_label(),
                    "new_pk": str(pk_val),
                    "new_label": f"{obj_label} (#{pk_val})",
                    "admin_prefix": admin_prefix,
                })
            except Exception as e:
                errors["__all__"] = str(e)
                await session.rollback()

    return templates.TemplateResponse("popup_form.html", {
        "request": request,
        "model_admin": model_admin,
        "model_name": model_admin.get_label(),
        "fields_info": fields_info,
        "errors": errors,
        "admin_prefix": admin_prefix,
        "fk_choices": fk_choices,
    })


async def _save_inlines(form_data, inline, session: AsyncSession, parent_pk) -> None:
    """Inline formadan kelgan ma'lumotlarni saqlash."""
    prefix = inline.model.__name__.lower()
    inline_mapper = sa_inspect(inline.model)
    inline_pk_name = inline_mapper.primary_key[0].key
    inline_fields = list(inline.fields) if inline.fields else [
        c.key for c in inline_mapper.columns
        if c.key not in {inline_pk_name, inline.fk_field}
    ]

    # Mavjud yozuvlarni yangilash + yangi qo'shish
    idx = 0
    while True:
        has_data = False
        data = {inline.fk_field: parent_pk}
        for field in inline_fields:
            key = f"{prefix}-{idx}-{field}"
            val = form_data.get(key)
            if val is not None:
                has_data = True
                data[field] = val
        if not has_data:
            break

        # O'chirish flag
        delete_key = f"{prefix}-{idx}-DELETE"
        should_delete = form_data.get(delete_key) == "1"

        pk_key = f"{prefix}-{idx}-pk"
        pk_val = form_data.get(pk_key)

        if pk_val:
            # Mavjud yozuvni yangilash yoki o'chirish
            pk_col = getattr(inline.model, inline_pk_name)
            obj = (await session.execute(
                select(inline.model).where(pk_col == pk_val)
            )).scalar_one_or_none()
            if obj:
                if should_delete:
                    await session.delete(obj)
                else:
                    for field in inline_fields:
                        key = f"{prefix}-{idx}-{field}"
                        val = form_data.get(key)
                        if val is not None:
                            setattr(obj, field, val)
        elif not should_delete:
            # Yangi yozuv qo'shish (agar kamida bitta field to'ldirilgan bo'lsa)
            any_filled = any(data.get(f) for f in inline_fields)
            if any_filled:
                new_obj = inline.model(**data)
                session.add(new_obj)

        idx += 1


def _cast_value(value: str, field_type: str, nullable: bool) -> Any:
    if value == "" and nullable:
        return None
    if field_type == "integer":
        return int(value) if value else 0
    elif field_type == "float":
        return float(value) if value else 0.0
    elif field_type == "boolean":
        return value in ("true", "True", "1", "on", "yes")
    elif field_type == "date":
        if not value:
            return None
        from datetime import date
        return date.fromisoformat(value)
    elif field_type == "datetime":
        if not value:
            return None
        from datetime import datetime
        value = value.replace("T", " ")
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                return datetime.strptime(value, fmt)
            except ValueError:
                continue
        return None
    return value
