import pytest


@pytest.mark.asyncio
class TestCSVExport:
    async def test_csv_export(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testproduct?export=csv")
        assert resp.status_code == 200
        assert "text/csv" in resp.headers.get("content-type", "")
        content = resp.text
        assert "name" in content
        assert "price" in content

    async def test_csv_export_with_search(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testproduct?export=csv&search=Product")
        assert resp.status_code == 200
        assert "text/csv" in resp.headers.get("content-type", "")


@pytest.mark.asyncio
class TestExcelExport:
    async def test_excel_export(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testproduct?export=excel")
        assert resp.status_code == 200
        ct = resp.headers.get("content-type", "")
        assert "spreadsheet" in ct or "octet-stream" in ct

    async def test_excel_export_with_filter(self, admin_client, seed_data):
        resp = await admin_client.get("/admin/testproduct?export=excel&in_stock=True")
        assert resp.status_code == 200
