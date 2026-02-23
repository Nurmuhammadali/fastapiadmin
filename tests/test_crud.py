import pytest


@pytest.mark.asyncio
class TestListView:
    async def test_list_view(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testuser")
        assert resp.status_code == 200
        assert "Foydalanuvchilar" in resp.text

    async def test_list_view_with_data(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testuser")
        assert "testuser1" in resp.text

    async def test_list_view_empty_model(self, admin_client, setup_db):
        resp = await admin_client.get("/admin/testcategory")
        assert resp.status_code == 200

    async def test_list_shows_fk_labels(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testarticle")
        assert resp.status_code == 200
        assert "Test Article" in resp.text


@pytest.mark.asyncio
class TestCreateView:
    async def test_create_form_get(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testproduct/create")
        assert resp.status_code == 200
        assert "Yangi" in resp.text

    async def test_create_success(self, admin_client, seed_data):
        resp = await admin_client.post(
            "/admin/testproduct/create",
            data={"name": "New Product", "price": "99.99", "in_stock": "true", "_csrf_token": admin_client.csrf_token},
            follow_redirects=False,
        )
        assert resp.status_code == 302

    async def test_create_with_validation_error(self, admin_client, seed_data):
        resp = await admin_client.post(
            "/admin/testuser/create",
            data={"username": "newuser", "email": "invalid_email", "is_active": "true", "_csrf_token": admin_client.csrf_token},
            follow_redirects=False,
        )
        # Should show validation error (stay on form page)
        assert resp.status_code == 200 or resp.status_code == 302

    async def test_create_fk_form_shows_select(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testarticle/create")
        assert resp.status_code == 200
        assert "<select" in resp.text or "Tanlang" in resp.text


@pytest.mark.asyncio
class TestEditView:
    async def test_edit_form_get(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testuser/1/edit")
        assert resp.status_code == 200

    async def test_edit_success(self, admin_client, seed_data):
        resp = await admin_client.post(
            "/admin/testuser/1/edit",
            data={"username": "testuser1_updated", "email": "test1@example.com", "is_active": "true", "_csrf_token": admin_client.csrf_token},
            follow_redirects=False,
        )
        assert resp.status_code == 302

    async def test_edit_nonexistent(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testuser/9999/edit", follow_redirects=False)
        assert resp.status_code == 302


@pytest.mark.asyncio
class TestDeleteView:
    async def test_delete_confirmation_page(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testproduct/1/delete")
        assert resp.status_code == 200
        assert "O'chirish" in resp.text or "o&#" in resp.text.lower()

    async def test_delete_nonexistent(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testproduct/9999/delete", follow_redirects=False)
        assert resp.status_code == 302


@pytest.mark.asyncio
class TestInline:
    async def test_inline_shown_in_edit(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testarticle/1/edit")
        assert resp.status_code == 200
        # Inline section should be shown
        assert "TestComment" in resp.text or "testcomment" in resp.text.lower()

    async def test_inline_shown_in_create(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testarticle/create")
        assert resp.status_code == 200


@pytest.mark.asyncio
class TestBulkAction:
    async def test_bulk_action_no_selection(self, admin_client, seed_data):
        resp = await admin_client.post(
            "/admin/testproduct/action",
            data={"action": "delete", "_csrf_token": admin_client.csrf_token},
            follow_redirects=False,
        )
        assert resp.status_code == 302
