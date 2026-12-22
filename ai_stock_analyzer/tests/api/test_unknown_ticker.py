"""Kode salah ketik tidak boleh menjanjikan "data terakhir" yang tidak pernah ada."""

from unittest.mock import AsyncMock

import pandas as pd
import pytest

from tests.support import login, seed_market


@pytest.mark.asyncio
async def test_sync_message_depends_on_whether_data_was_ever_stored(
    client, db_session, monkeypatch
):
    await seed_market(db_session)
    headers = await login(client)
    fetch = AsyncMock(return_value=pd.DataFrame())
    monkeypatch.setattr("app.api.routers.stocks.fetch_stock_history_async", fetch)

    async def message(ticker):
        response = await client.post(f"/api/v1/stocks/{ticker}/sync", headers=headers)
        assert response.status_code == 503, response.text
        return response.json()["detail"]["message"]

    unknown = await message("ZZZZ.JK")
    assert "Periksa penulisan kodenya" in unknown and "data terakhir" not in unknown
    assert "data terakhir dipertahankan" in await message("BBCA.JK")
    fetch.side_effect = RuntimeError("provider down")
    assert "data terakhir" not in await message("ZZZZ.JK")
    assert "data terakhir dipertahankan" in await message("BBCA.JK")
