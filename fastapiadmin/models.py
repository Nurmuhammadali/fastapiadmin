from typing import Any, Callable, Optional, Sequence, Type
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import DeclarativeBase, RelationshipProperty


class InlineAdmin:
    """Inline model displayed inside a parent model's form."""
    model: Type[DeclarativeBase]
    fk_field: str = ""  # FK field name pointing to the parent model
    fields: Sequence[str] = ()
    extra: int = 1  # Number of empty forms


class ModelAdmin:
    """Admin configuration class for a SQLAlchemy model."""

    model: Type[DeclarativeBase]

    # Display columns
    list_display: Sequence[str] = ()
    list_display_links: Sequence[str] = ()
    list_filter: Sequence[str] = ()
    search_fields: Sequence[str] = ()

    # Form settings
    form_fields: Sequence[str] = ()
    form_exclude: Sequence[str] = ()
    readonly_fields: Sequence[str] = ()

    # Pagination
    list_per_page: int = 25

    # Ordering
    ordering: Optional[str] = None
    ordering_dir: str = "asc"

    # Export
    export_fields: Sequence[str] = ()
    can_export: bool = True

    # File upload
    file_fields: dict[str, str] = {}  # {field_name: upload_dir}

    # CRUD permissions
    can_create: bool = True
    can_edit: bool = True
    can_delete: bool = True

    # Dashboard widget
    icon: str = "bi-table"
    label: Optional[str] = None

    # Validation
    validators: dict[str, list[Callable]] = {}  # {"field_name": [validator_func, ...]}

    # Bulk actions
    actions: list[dict] = []  # [{"name": "delete", "label": "Delete selected", "func": callable}]

    # Inline editing
    inlines: list[Type[InlineAdmin]] = []

    # Fieldsets — form sections
    fieldsets: list[tuple] = []
    # [("Section name", {"fields": ["f1", "f2"], "classes": ["collapse"]})]

    # Prepopulated fields — auto-filled fields
    prepopulated_fields: dict[str, tuple] = {}
    # {"slug": ("title",)}

    # Date hierarchy — date-based navigation
    date_hierarchy: Optional[str] = None

    # List editable — edit fields directly in list view
    list_editable: Sequence[str] = ()

    # Save on top — show save buttons at the top of the form
    save_on_top: bool = False

    # Sortable by — only allow sorting by these columns (None = all)
    sortable_by: Optional[Sequence[str]] = None

    # Show full result count — show unfiltered total count
    show_full_result_count: bool = True

    # List max show all — max items for "Show all" button
    list_max_show_all: int = 200

    # Save as — "Save as new" button in edit form
    save_as: bool = False
    save_as_continue: bool = True

    # View on site — link to the object's frontend page
    view_on_site: bool = False

    # Select related — eager load FK relationships with joinedload
    list_select_related: Sequence[str] = ()

    # Prefetch related — eager load M2M/reverse FK with selectinload
    list_prefetch_related: Sequence[str] = ()

    # Filter horizontal/vertical — dual-panel M2M widget
    filter_horizontal: Sequence[str] = ()
    filter_vertical: Sequence[str] = ()

    # Autocomplete fields — AJAX search for FK/M2M
    autocomplete_fields: Sequence[str] = ()

    # Raw ID fields — plain ID input for FK
    raw_id_fields: Sequence[str] = ()

    def has_add_permission(self, request, user, auth_backend=None) -> bool:
        """Check if user can add objects. Override for custom logic."""
        perms = self.get_permissions(user, auth_backend, self.model.__name__.lower())
        return perms["can_create"]

    def has_change_permission(self, request, user, obj=None, auth_backend=None) -> bool:
        """Check if user can edit objects (optionally specific obj). Override for custom logic."""
        perms = self.get_permissions(user, auth_backend, self.model.__name__.lower())
        return perms["can_edit"]

    def has_delete_permission(self, request, user, obj=None, auth_backend=None) -> bool:
        """Check if user can delete objects (optionally specific obj). Override for custom logic."""
        perms = self.get_permissions(user, auth_backend, self.model.__name__.lower())
        return perms["can_delete"]

    def has_view_permission(self, request, user, obj=None, auth_backend=None) -> bool:
        """Check if user can view objects (optionally specific obj). Override for custom logic."""
        perms = self.get_permissions(user, auth_backend, self.model.__name__.lower())
        return perms["can_view"]

    def get_urls(self) -> list[dict]:
        """Custom URL routes for this model admin.
        Return a list of dicts: {"path": "report/", "method": ["GET"], "handler": async_func, "name": "report"}
        Handler receives: (request, session, templates, admin_prefix, model_admin)
        """
        return []

    def get_label(self) -> str:
        if self.label:
            return self.label
        return self.model.__name__

    def get_list_display(self) -> list[str]:
        if self.list_display:
            return list(self.list_display)
        mapper = sa_inspect(self.model)
        return [c.key for c in mapper.columns]

    def get_list_display_links(self) -> list[str]:
        if self.list_display_links:
            return list(self.list_display_links)
        display = self.get_list_display()
        return [display[0]] if display else []

    def get_form_fields(self) -> list[str]:
        mapper = sa_inspect(self.model)
        if self.form_fields:
            return list(self.form_fields)
        pk_cols = {c.key for c in mapper.primary_key}
        fields = [
            c.key for c in mapper.columns
            if c.key not in pk_cols and c.key not in self.form_exclude
        ]
        return fields

    def get_pk_name(self) -> str:
        mapper = sa_inspect(self.model)
        return mapper.primary_key[0].key

    def get_column_type(self, field: str) -> str:
        mapper = sa_inspect(self.model)
        for col in mapper.columns:
            if col.key == field:
                # Return foreign_key type if column has FK
                if col.foreign_keys:
                    return "foreign_key"
                type_name = type(col.type).__name__.lower()
                if "int" in type_name:
                    return "integer"
                elif "float" in type_name or "numeric" in type_name or "decimal" in type_name:
                    return "float"
                elif "bool" in type_name:
                    return "boolean"
                elif "date" in type_name and "time" not in type_name:
                    return "date"
                elif "datetime" in type_name or "timestamp" in type_name:
                    return "datetime"
                elif "text" in type_name:
                    return "text"
                elif "json" in type_name:
                    return "json"
                else:
                    return "string"
        return "string"

    def get_field_info(self, field: str) -> dict[str, Any]:
        mapper = sa_inspect(self.model)
        for col in mapper.columns:
            if col.key == field:
                info: dict[str, Any] = {
                    "name": field,
                    "type": self.get_column_type(field),
                    "nullable": col.nullable,
                    "default": col.default,
                    "is_file": field in self.file_fields,
                    "readonly": field in self.readonly_fields,
                    "is_fk": bool(col.foreign_keys),
                }
                if col.foreign_keys:
                    fk = list(col.foreign_keys)[0]
                    info["related_table"] = fk.column.table.name
                    info["related_column"] = fk.column.name
                return info
        return {
            "name": field, "type": "string", "nullable": True,
            "default": None, "is_file": False, "readonly": False, "is_fk": False,
        }

    def get_export_fields(self) -> list[str]:
        if self.export_fields:
            return list(self.export_fields)
        return self.get_list_display()

    def validate(self, data: dict) -> dict[str, str]:
        """Run all field validations. Returns a dict of errors."""
        errors: dict[str, str] = {}
        for field_name, value in data.items():
            # clean_<fieldname> method pattern
            clean_method = getattr(self, f"clean_{field_name}", None)
            if clean_method:
                try:
                    data[field_name] = clean_method(value)
                except ValueError as e:
                    errors[field_name] = str(e)
            # Check validators dict
            if field_name in self.validators:
                for validator_func in self.validators[field_name]:
                    try:
                        validator_func(value)
                    except (ValueError, TypeError) as e:
                        errors[field_name] = str(e)
                        break
        return errors

    def get_permissions(self, user, auth_backend=None, model_name: str = "") -> dict[str, bool]:
        """Get CRUD permissions for the user."""
        if not user:
            return {"can_view": True, "can_create": self.can_create, "can_edit": self.can_edit, "can_delete": self.can_delete}
        if user.is_superuser:
            return {"can_view": True, "can_create": self.can_create, "can_edit": self.can_edit, "can_delete": self.can_delete}
        if not auth_backend:
            return {"can_view": True, "can_create": self.can_create, "can_edit": self.can_edit, "can_delete": self.can_delete}
        name = model_name or self.model.__name__.lower()
        return {
            "can_view": auth_backend.has_permission(user, name, "view"),
            "can_create": self.can_create and auth_backend.has_permission(user, name, "create"),
            "can_edit": self.can_edit and auth_backend.has_permission(user, name, "edit"),
            "can_delete": self.can_delete and auth_backend.has_permission(user, name, "delete"),
        }

    def get_readonly_fields(self, user) -> list[str]:
        """Return readonly fields based on user."""
        return list(self.readonly_fields)

    def get_actions(self) -> list[dict]:
        """Return default + custom actions."""
        defaults = [{"name": "delete", "label": "Delete selected", "func": None}]
        return defaults + list(self.actions)

    async def get_queryset(self, request, session):
        """Base queryset hook. Override to add custom filters."""
        from sqlalchemy import select
        return select(self.model)

    async def save_model(self, request, obj, session, is_create: bool):
        """Called after model is saved. Override to add custom logic."""
        pass

    async def save_related(self, request, obj, session):
        """Called after related (inline) data is saved."""
        pass

    def get_column_label(self, field_or_callable) -> str:
        """Get column header. Supports short_description attribute."""
        if callable(field_or_callable) and not isinstance(field_or_callable, str):
            return getattr(field_or_callable, "short_description", field_or_callable.__name__)
        if isinstance(field_or_callable, str):
            method = getattr(self, field_or_callable, None)
            if method and callable(method):
                return getattr(method, "short_description", field_or_callable)
        return str(field_or_callable)

    def resolve_list_display_value(self, field_or_callable, obj):
        """Get value for a list_display entry. Calls callables or methods."""
        if callable(field_or_callable) and not isinstance(field_or_callable, str):
            return field_or_callable(obj)
        if isinstance(field_or_callable, str):
            method = getattr(self, field_or_callable, None)
            if method and callable(method):
                return method(obj)
            return getattr(obj, field_or_callable, "")
        return ""

    def get_columns_info(self) -> list[dict]:
        """Return column metadata for each list_display entry."""
        columns = []
        display = self.list_display if self.list_display else ()
        if not display:
            mapper = sa_inspect(self.model)
            display = tuple(c.key for c in mapper.columns)

        for entry in display:
            if callable(entry) and not isinstance(entry, str):
                col_info = {
                    "key": entry.__name__,
                    "label": getattr(entry, "short_description", entry.__name__),
                    "sortable": bool(getattr(entry, "admin_order_field", None)),
                    "admin_order_field": getattr(entry, "admin_order_field", None),
                    "boolean": getattr(entry, "boolean", False),
                    "is_field": False,
                }
            elif isinstance(entry, str):
                method = getattr(self, entry, None)
                if method and callable(method):
                    col_info = {
                        "key": entry,
                        "label": getattr(method, "short_description", entry),
                        "sortable": bool(getattr(method, "admin_order_field", None)),
                        "admin_order_field": getattr(method, "admin_order_field", None),
                        "boolean": getattr(method, "boolean", False),
                        "is_field": False,
                    }
                else:
                    is_sortable = True
                    if self.sortable_by is not None:
                        is_sortable = entry in self.sortable_by
                    col_info = {
                        "key": entry,
                        "label": entry,
                        "sortable": is_sortable,
                        "admin_order_field": entry if is_sortable else None,
                        "boolean": self.get_column_type(entry) == "boolean",
                        "is_field": True,
                    }
            else:
                col_info = {
                    "key": str(entry),
                    "label": str(entry),
                    "sortable": False,
                    "admin_order_field": None,
                    "boolean": False,
                    "is_field": False,
                }
            columns.append(col_info)
        return columns

    def get_fieldsets(self) -> list[dict]:
        """Return fieldsets data. If empty, all form_fields in a single section."""
        if self.fieldsets:
            result = []
            for title, options in self.fieldsets:
                result.append({
                    "title": title,
                    "fields": list(options.get("fields", [])),
                    "classes": list(options.get("classes", [])),
                })
            return result
        # Default: all fields in one section
        return [{
            "title": None,
            "fields": self.get_form_fields(),
            "classes": [],
        }]

    def get_list_editable(self) -> list[str]:
        """Exclude fields that are in list_display_links."""
        link_fields = set(self.get_list_display_links())
        return [f for f in self.list_editable if f not in link_fields]

    def get_m2m_fields(self) -> list[dict]:
        """Detect M2M relationships. Returns relationships with a secondary table."""
        mapper = sa_inspect(self.model)
        m2m_fields = []
        for rel in mapper.relationships:
            if rel.secondary is not None:
                related_model = rel.mapper.class_
                related_mapper = sa_inspect(related_model)
                related_pk = related_mapper.primary_key[0].key
                m2m_fields.append({
                    "name": rel.key,
                    "related_model": related_model,
                    "related_pk": related_pk,
                    "secondary_table": rel.secondary,
                })
        return m2m_fields

    def get_view_on_site_url(self, obj) -> Optional[str]:
        """Return the object's frontend URL. Override for custom URLs."""
        if not self.view_on_site:
            return None
        pk = getattr(obj, self.get_pk_name(), None)
        if pk is not None:
            return f"/{self.model.__name__.lower()}/{pk}"
        return None
