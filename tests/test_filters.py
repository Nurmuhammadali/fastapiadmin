import pytest


@pytest.mark.asyncio
class TestSearch:
    async def test_search_by_name(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testuser?search=testuser1")
        assert resp.status_code == 200
        assert "testuser1" in resp.text

    async def test_search_no_results(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testuser?search=nonexistent_query_xyz")
        assert resp.status_code == 200
        assert "topilmadi" in resp.text.lower() or "Ma'lumot" in resp.text


@pytest.mark.asyncio
class TestFilter:
    async def test_filter_by_field(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testuser?is_active=True")
        assert resp.status_code == 200

    async def test_filter_product_in_stock(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testproduct?in_stock=True")
        assert resp.status_code == 200


@pytest.mark.asyncio
class TestOrdering:
    async def test_order_asc(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testuser?order_by=username&order_dir=asc")
        assert resp.status_code == 200

    async def test_order_desc(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testuser?order_by=username&order_dir=desc")
        assert resp.status_code == 200


@pytest.mark.asyncio
class TestPagination:
    async def test_page_param(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testuser?page=1")
        assert resp.status_code == 200

    async def test_page_out_of_range(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testuser?page=999")
        assert resp.status_code == 200
