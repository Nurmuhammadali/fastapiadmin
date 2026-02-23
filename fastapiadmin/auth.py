import hashlib
import hmac
import secrets
import time
from typing import Optional
from dataclasses import dataclass, field
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from starlette.requests import Request
from starlette.responses import RedirectResponse


@dataclass
class AdminGroup:
    name: str
    permissions: list[str] = field(default_factory=list)


@dataclass
class AdminUser:
    username: str
    password_hash: str
    salt: str = ""
    is_superuser: bool = True
    permissions: list[str] = field(default_factory=list)
    groups: list[str] = field(default_factory=list)

    @staticmethod
    def hash_password(password: str, salt: str = "") -> str:
        if not salt:
            salt = secrets.token_hex(16)
        hashed = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000)
        return f"{salt}${hashed.hex()}"

    def verify_password(self, password: str) -> bool:
        parts = self.password_hash.split("$", 1)
        if len(parts) != 2:
            return False
        salt, _ = parts
        return self.password_hash == AdminUser.hash_password(password, salt)


class AuthBackend:
    def __init__(self, secret_key: str, token_expiry: int = 86400):
        self.secret_key = secret_key
        self.serializer = URLSafeTimedSerializer(secret_key)
        self.token_expiry = token_expiry
        self.users: dict[str, AdminUser] = {}
        self.groups: dict[str, AdminGroup] = {}

    def add_user(self, username: str, password: str, is_superuser: bool = True) -> AdminUser:
        user = AdminUser(
            username=username,
            password_hash=AdminUser.hash_password(password),
            is_superuser=is_superuser,
        )
        self.users[username] = user
        return user

    def add_group(self, name: str, permissions: list[str] = None) -> AdminGroup:
        group = AdminGroup(name=name, permissions=permissions or [])
        self.groups[name] = group
        return group

    def add_user_to_group(self, username: str, group_name: str) -> None:
        user = self.users.get(username)
        if user and group_name in self.groups and group_name not in user.groups:
            user.groups.append(group_name)

    def remove_user_from_group(self, username: str, group_name: str) -> None:
        user = self.users.get(username)
        if user and group_name in user.groups:
            user.groups.remove(group_name)

    def get_all_permissions(self, user: AdminUser) -> set[str]:
        """Shaxsiy + guruh ruxsatlarini birlashtirish."""
        perms = set(user.permissions)
        for group_name in user.groups:
            group = self.groups.get(group_name)
            if group:
                perms.update(group.permissions)
        return perms

    def authenticate(self, username: str, password: str) -> Optional[AdminUser]:
        user = self.users.get(username)
        if user and user.verify_password(password):
            return user
        return None

    def create_token(self, username: str) -> str:
        return self.serializer.dumps({"username": username})

    def get_current_user(self, request: Request) -> Optional[AdminUser]:
        token = request.cookies.get("admin_token")
        if not token:
            return None
        try:
            data = self.serializer.loads(token, max_age=self.token_expiry)
            return self.users.get(data["username"])
        except (BadSignature, SignatureExpired):
            return None

    def login_required(self, request: Request, admin_prefix: str = "/admin") -> Optional[RedirectResponse]:
        user = self.get_current_user(request)
        if not user:
            return RedirectResponse(url=f"{admin_prefix}/login", status_code=302)
        return None

    def generate_csrf_token(self, session_id: str) -> str:
        """CSRF token generatsiya qilish."""
        timestamp = str(int(time.time()))
        msg = f"{session_id}:{timestamp}"
        signature = hmac.new(
            self.secret_key.encode(), msg.encode(), hashlib.sha256
        ).hexdigest()
        return f"{timestamp}:{signature}"

    def validate_csrf_token(self, token: str, session_id: str, max_age: int = 3600) -> bool:
        """CSRF token ni tekshirish."""
        if not token:
            return False
        parts = token.split(":", 1)
        if len(parts) != 2:
            return False
        timestamp_str, signature = parts
        try:
            timestamp = int(timestamp_str)
        except ValueError:
            return False
        if time.time() - timestamp > max_age:
            return False
        msg = f"{session_id}:{timestamp_str}"
        expected = hmac.new(
            self.secret_key.encode(), msg.encode(), hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(signature, expected)

    def has_permission(self, user: "AdminUser", model_name: str, action: str) -> bool:
        """User ning model uchun ruxsatini tekshirish (shaxsiy + guruh)."""
        if user.is_superuser:
            return True
        perm = f"{model_name}.{action}"
        return perm in self.get_all_permissions(user)
