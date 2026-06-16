"""The static demo UI is served by the app (no Redis/PG needed for these routes)."""

import httpx
import pytest

from apps.api.main import create_app

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_index_and_assets_are_served() -> None:
    app = create_app(context=None)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        index = await client.get("/")
        assert index.status_code == 200
        assert "Memory pipeline" in index.text

        js = await client.get("/static/app.js")
        assert js.status_code == 200
        assert "renderPipeline" in js.text

        css = await client.get("/static/style.css")
        assert css.status_code == 200
