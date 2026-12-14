from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest
from httpx import AsyncClient


# Fungsi bantuan untuk mendapatkan token auth
async def get_auth_token(client: AsyncClient, email="testuser@example.com"):
    # Coba register dulu, abaikan error jika sudah ada
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password123", "full_name": "Test User"},
    )
    # Dapatkan token
    resp = await client.post(
        "/api/v1/auth/token",
        json={"email": email, "password": "password123"},
    )
    return resp.json()["access_token"]


@pytest.mark.asyncio
async def test_get_stocks_empty(client: AsyncClient):
    """Test get stocks saat belum ada data."""
    response = await client.get("/api/v1/stocks")
    assert response.status_code == 200
    assert response.json()["data"] == []


@pytest.mark.asyncio
async def test_sync_stock_data_success(client: AsyncClient):
    """Test sinkronisasi data saham dengan mock market data."""

    # Mock return value untuk yfinance fetch info
    mock_info = {
        "longName": "Bank Central Asia Tbk",
        "sector": "Financial",
        "exchange": "JKSE",
        "currency": "IDR",
    }

    # Mock return value untuk yfinance fetch history
    dates = pd.date_range(start="2023-01-01", periods=100, freq="B")
    mock_history = pd.DataFrame(
        {
            "trading_date": dates,
            "open": np.linspace(8000, 9000, 100),
            "high": np.linspace(8100, 9100, 100),
            "low": np.linspace(7900, 8900, 100),
            "close": np.linspace(8050, 9050, 100),
            "volume": np.random.randint(1000000, 5000000, 100),
        }
    )

    # Patch fungsi async market_data
    with (
        patch("app.api.routers.stocks.fetch_stock_info_async", return_value=mock_info),
        patch("app.api.routers.stocks.fetch_stock_history_async", return_value=mock_history),
    ):
        response = await client.post(
            "/api/v1/stocks/BBCA.JK/sync",
            headers={"Authorization": "Bearer " + await get_auth_token(client)},
        )

        assert response.status_code == 200
        data = response.json()
        assert "Sinkronisasi berhasil" in data["message"]
        assert data["total_days_synced"] == 100


def _history_with_bad_candle(high_offset):
    dates = pd.date_range(start="2023-01-02", periods=100, freq="B")
    close = np.linspace(7500, 8000, 100)
    frame = pd.DataFrame(
        {
            "trading_date": dates,
            "open": close - 20,
            "high": close + 30,
            "low": close - 40,
            "close": close,
            "volume": np.full(100, 1_000_000),
        }
    )
    # Hari ke-10: high sedikit di bawah close, seperti hasil auto_adjust dividen di Yahoo.
    frame.loc[10, "high"] = frame.loc[10, "close"] - high_offset
    return frame


@pytest.mark.asyncio
@pytest.mark.parametrize("offset, expected", [(1e-12 * 7500, 200), (0.5, 502)])
async def test_sync_tolerates_float_rounding_but_rejects_broken_candles(
    client: AsyncClient, offset, expected
):
    """Galat pembulatan float dari harga yang disesuaikan diterima; selisih nyata ditolak."""
    with (
        patch("app.api.routers.stocks.fetch_stock_info_async", return_value={}),
        patch(
            "app.api.routers.stocks.fetch_stock_history_async",
            return_value=_history_with_bad_candle(offset),
        ),
    ):
        response = await client.post(
            "/api/v1/stocks/BBCA.JK/sync",
            headers={"Authorization": "Bearer " + await get_auth_token(client)},
        )
    assert response.status_code == expected, response.text
    if expected == 200:
        chart = await client.get("/api/v1/stocks/BBCA.JK/chart?period=1y&limit=500")
        rows = chart.json()["data"]
        assert all(r["high"] >= max(r["open"], r["close"]) for r in rows)
        assert all(r["low"] <= min(r["open"], r["close"]) for r in rows)


@pytest.mark.asyncio
async def test_resync_keeps_revision_unless_prices_really_change(client: AsyncClient):
    """Yahoo menggeser harga yang disesuaikan dividen tipis di setiap permintaan (2952.1621 vs
    2952.1619). Revisi data hanya boleh berubah bila harga benar-benar berubah."""
    headers = {"Authorization": "Bearer " + await get_auth_token(client)}
    base = _history_with_bad_candle(0)
    price_columns = ["open", "high", "low", "close"]

    async def sync(frame):
        with (
            patch("app.api.routers.stocks.fetch_stock_info_async", return_value={}),
            patch("app.api.routers.stocks.fetch_stock_history_async", return_value=frame),
        ):
            response = await client.post("/api/v1/stocks/BBCA.JK/sync", headers=headers)
        assert response.status_code == 200, response.text
        return response.json()["metadata"]["data_revision"]

    first = await sync(base.copy())
    drifted = base.copy()
    drifted[price_columns] = drifted[price_columns] - 0.0002
    assert await sync(drifted) == first
    adjusted = base.copy()
    adjusted[price_columns] = adjusted[price_columns] * 0.99  # penyesuaian dividen baru
    assert await sync(adjusted) != first


@pytest.mark.asyncio
async def test_get_stocks_list_after_sync(client: AsyncClient):
    """Test get stocks list setelah ada data yang disync."""
    mock_info = {
        "longName": "Bank Central Asia Tbk",
        "sector": "Financial",
        "exchange": "JKSE",
        "currency": "IDR",
    }
    dates = pd.date_range(start="2023-01-01", periods=10, freq="B")
    mock_history = pd.DataFrame(
        {
            "trading_date": dates,
            "open": np.linspace(8000, 9000, 10),
            "high": np.linspace(8100, 9100, 10),
            "low": np.linspace(7900, 8900, 10),
            "close": np.linspace(8050, 9050, 10),
            "volume": np.random.randint(1000000, 5000000, 10),
        }
    )
    with (
        patch("app.api.routers.stocks.fetch_stock_info_async", return_value=mock_info),
        patch("app.api.routers.stocks.fetch_stock_history_async", return_value=mock_history),
    ):
        await client.post(
            "/api/v1/stocks/BBCA.JK/sync",
            headers={"Authorization": "Bearer " + await get_auth_token(client)},
        )

    response = await client.get("/api/v1/stocks")
    assert response.status_code == 200
    data = response.json()
    assert len(data["data"]) > 0
    assert data["data"][0]["ticker"] == "BBCA.JK"
    assert data["data"][0]["company_name"] == "Bank Central Asia Tbk"


@pytest.mark.asyncio
async def test_get_stock_chart(client: AsyncClient):
    """Test get chart data."""
    mock_info = {
        "longName": "Bank Central Asia Tbk",
        "sector": "Financial",
        "exchange": "JKSE",
        "currency": "IDR",
    }
    dates = pd.date_range(start="2023-01-01", periods=30, freq="B")
    mock_history = pd.DataFrame(
        {
            "trading_date": dates,
            "open": np.linspace(8000, 9000, 30),
            "high": np.linspace(8100, 9100, 30),
            "low": np.linspace(7900, 8900, 30),
            "close": np.linspace(8050, 9050, 30),
            "volume": np.random.randint(1000000, 5000000, 30),
        }
    )
    with (
        patch("app.api.routers.stocks.fetch_stock_info_async", return_value=mock_info),
        patch("app.api.routers.stocks.fetch_stock_history_async", return_value=mock_history),
    ):
        await client.post(
            "/api/v1/stocks/BBCA.JK/sync",
            headers={"Authorization": "Bearer " + await get_auth_token(client)},
        )

    response = await client.get("/api/v1/stocks/BBCA.JK/chart?days=30")
    assert response.status_code == 200
    data = response.json()
    assert len(data["data"]) == 30
    assert "close" in data["data"][0]
    assert "volume" in data["data"][0]
    assert "trading_date" in data["data"][0]


@pytest.mark.asyncio
async def test_get_stock_chart_not_found(client: AsyncClient):
    """Test get chart untuk saham yang tidak ada."""
    response = await client.get("/api/v1/stocks/TIDAKADA/chart")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_watchlist_crud(client: AsyncClient):
    """Test Create, Read, Delete watchlist."""
    token = await get_auth_token(client)
    headers = {"Authorization": f"Bearer {token}"}

    mock_info = {
        "longName": "Bank Central Asia Tbk",
        "sector": "Financial",
        "exchange": "JKSE",
        "currency": "IDR",
    }
    dates = pd.date_range(start="2023-01-01", periods=10, freq="B")
    mock_history = pd.DataFrame(
        {
            "trading_date": dates,
            "open": np.linspace(8000, 9000, 10),
            "high": np.linspace(8100, 9100, 10),
            "low": np.linspace(7900, 8900, 10),
            "close": np.linspace(8050, 9050, 10),
            "volume": np.random.randint(1000000, 5000000, 10),
        }
    )
    with (
        patch("app.api.routers.stocks.fetch_stock_info_async", return_value=mock_info),
        patch("app.api.routers.stocks.fetch_stock_history_async", return_value=mock_history),
    ):
        await client.post(
            "/api/v1/stocks/BBCA.JK/sync",
            headers={"Authorization": "Bearer " + await get_auth_token(client)},
        )

    # 1. Pastikan watchlist kosong
    response = await client.get("/api/v1/stocks/watchlist", headers=headers)
    assert response.status_code == 200
    assert response.json() == []

    # 2. Add ke watchlist
    response = await client.post(
        "/api/v1/stocks/watchlist",
        json={"ticker": "BBCA.JK", "notes": "Saham bluechip"},
        headers=headers,
    )
    assert response.status_code == 201
    data = response.json()
    assert data["stock_ticker"] == "BBCA.JK"
    assert data["notes"] == "Saham bluechip"

    # 3. Add saham yang tidak ada (harus 404)
    response = await client.post(
        "/api/v1/stocks/watchlist", json={"ticker": "NGGA_ADA", "notes": ""}, headers=headers
    )
    assert response.status_code == 404

    # 4. Add duplikat (harus 409)
    response = await client.post(
        "/api/v1/stocks/watchlist", json={"ticker": "BBCA.JK", "notes": "Lagi"}, headers=headers
    )
    assert response.status_code == 409

    # 5. Cek list watchlist lagi
    response = await client.get("/api/v1/stocks/watchlist", headers=headers)
    data = response.json()
    assert len(data) == 1
    assert data[0]["stock_ticker"] == "BBCA.JK"

    # 6. Delete watchlist
    response = await client.delete("/api/v1/stocks/watchlist/BBCA.JK", headers=headers)
    assert response.status_code == 204

    # 7. Pastikan sudah terhapus
    response = await client.get("/api/v1/stocks/watchlist", headers=headers)
    assert response.json() == []
