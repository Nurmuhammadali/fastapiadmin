import pytest
from fastapiadmin.auth import AdminUser, AuthBackend


class TestAdminUser:
    def test_hash_password(self):
        hashed = AdminUser.hash_password("test123")
        assert "$" in hashed
        parts = hashed.split("$")
        assert len(parts) == 2

    def test_verify_password(self):
        user = AdminUser(
            username="test",
            password_hash=AdminUser.hash_password("mypass"),
        )
        assert user.verify_password("mypass") is True
        assert user.verify_password("wrong") is False

    def test_verify_password_bad_hash(self):
        user = AdminUser(username="test", password_hash="nohash")
        assert user.verify_password("anything") is False


class TestAuthBackend:
    def test_add_user(self, auth):
        user = auth.users.get("admin")
        assert user is not None
        assert user.username == "admin"
        assert user.is_superuser is True

    def test_authenticate_success(self, auth):
        user = auth.authenticate("admin", "admin123")
        assert user is not None
        assert user.username == "admin"

    def test_authenticate_failure(self, auth):
        assert auth.authenticate("admin", "wrongpass") is None
        assert auth.authenticate("nonexistent", "admin123") is None

    def test_create_and_validate_token(self, auth):
        token = auth.create_token("admin")
        assert token is not None
        assert len(token) > 0

    def test_csrf_token_generation(self, auth):
        token = auth.generate_csrf_token("session123")
        assert ":" in token
        parts = token.split(":")
        assert len(parts) == 2

    def test_csrf_token_validation(self, auth):
        token = auth.generate_csrf_token("session123")
        assert auth.validate_csrf_token(token, "session123") is True

    def test_csrf_token_invalid_session(self, auth):
        token = auth.generate_csrf_token("session123")
        assert auth.validate_csrf_token(token, "different_session") is False

    def test_csrf_token_empty(self, auth):
        assert auth.validate_csrf_token("", "session") is False
        assert auth.validate_csrf_token(None, "session") is False

    def test_csrf_token_malformed(self, auth):
        assert auth.validate_csrf_token("no_colon_here", "session") is False
        assert auth.validate_csrf_token("abc:xyz", "session") is False

    def test_has_permission_superuser(self, auth):
        user = auth.users["admin"]
        assert auth.has_permission(user, "anymodel", "view") is True
        assert auth.has_permission(user, "anymodel", "delete") is True

    def test_has_permission_limited(self, auth):
        user = auth.users["editor"]
        assert auth.has_permission(user, "testarticle", "view") is True
        assert auth.has_permission(user, "testarticle", "create") is True
        assert auth.has_permission(user, "testarticle", "delete") is False
        assert auth.has_permission(user, "testuser", "view") is False


@pytest.mark.asyncio
class TestAuthRoutes:
    async def test_login_page(self, client):
        resp = await client.get("/admin/login")
        assert resp.status_code == 200
        assert "Kirish" in resp.text

    async def test_login_success(self, client):
        resp = await client.post(
            "/admin/login",
            data={"username": "admin", "password": "admin123", "_csrf_token": ""},
            follow_redirects=False,
        )
        assert resp.status_code == 302
        assert "admin_token" in resp.cookies

    async def test_login_failure(self, client):
        resp = await client.post(
            "/admin/login",
            data={"username": "admin", "password": "wrong", "_csrf_token": ""},
            follow_redirects=False,
        )
        assert resp.status_code == 200
        assert "noto'g'ri" in resp.text.lower() or "noto&#" in resp.text.lower()

    async def test_logout(self, admin_client):
        resp = await admin_client.get("/admin/logout", follow_redirects=False)
        assert resp.status_code == 302

    async def test_login_required_redirect(self, client):
        resp = await client.get("/admin/", follow_redirects=False)
        assert resp.status_code == 302
        assert "/login" in resp.headers.get("location", "")
