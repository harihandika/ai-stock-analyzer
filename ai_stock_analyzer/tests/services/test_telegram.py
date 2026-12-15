"""Alert yang terpicu dikirim ke Telegram pemilik, sekali, tanpa menggagalkan evaluasi."""

import json
from datetime import date

import httpx
import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.domain.models.models import AlertEvent, DailyPrice
from app.services.alerts import evaluate_alerts
from app.services.formatting import format_number
from app.services.telegram import describe_alert
from tests.support import login, seed_market


def test_message_is_indonesian_and_readable(monkeypatch):
    monkeypatch.setattr(settings, "APP_PUBLIC_URL", "http://localhost:3000/")
    assert format_number(6000) == "6.000"
    assert format_number(2952.1621) == "2.952,16"
    text = describe_alert(
        "BBCA.JK",
        {
            "kind": "price",
            "direction": "below",
            "threshold": 5700,
            "value": 5675.0,
            "market_as_of": "2026-12-15",
            "source": "Yahoo Finance",
            "note": "Stop loss rencana",
        },
    )
    assert text.splitlines() == [
        "🔔 BBCA.JK: Harga penutupan turun melewati 5.700 (penutupan 5.675)",
        "Stop loss rencana",
        "Data 2026-12-15 · Yahoo Finance",
        "http://localhost:3000/stock/BBCA.JK",
    ]


@pytest.fixture
def telegram(monkeypatch):
    monkeypatch.setattr(settings, "TELEGRAM_BOT_TOKEN", "123:secret-token")
    monkeypatch.setattr(settings, "TELEGRAM_CHAT_ID", "42")
    monkeypatch.setattr(settings, "TELEGRAM_OWNER_EMAIL", "Owner@Example.com")
    sent, state = [], {"status": 200}

    def handler(request):
        sent.append((request.url.path, json.loads(request.content)))
        if state["status"] != 200:
            return httpx.Response(state["status"], json={"ok": False, "description": "down"})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs),
    )
    return sent, state


async def crossing(client, db_session, monkeypatch, email):
    """Alert harga milik `email` yang terpicu pada sesi baru."""
    from app.services import alerts

    headers = await login(client, email)
    created = await client.post(
        "/api/v1/alerts",
        headers=headers,
        json={
            "ticker": "BBCA.JK",
            "kind": "price",
            "threshold": 110,
            "direction": "above",
            "note": "Target rencana",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["note"] == "Target rencana"
    monkeypatch.setattr(alerts, "metadata", lambda *args: {"data_state": "fresh"})
    await evaluate_alerts(db_session)  # baseline
    db_session.add(
        DailyPrice(
            stock_ticker="BBCA.JK",
            trading_date=date(2025, 3, 2),
            open=115,
            high=120,
            low=110,
            close=115,
            volume=1000,
        )
    )
    await db_session.commit()


@pytest.mark.asyncio
async def test_owner_alert_is_sent_once(client, db_session, monkeypatch, telegram):
    sent, _ = telegram
    await seed_market(db_session)
    await crossing(client, db_session, monkeypatch, "owner@example.com")
    await evaluate_alerts(db_session)
    await evaluate_alerts(db_session)
    assert len(sent) == 1
    path, body = sent[0]
    assert path == "/bot123:secret-token/sendMessage" and body["chat_id"] == "42"
    assert body["text"].startswith("🔔 BBCA.JK: Harga penutupan naik melewati 110")
    assert "Target rencana" in body["text"]


@pytest.mark.asyncio
async def test_other_users_alerts_are_not_sent(client, db_session, monkeypatch, telegram):
    sent, _ = telegram
    await seed_market(db_session)
    await crossing(client, db_session, monkeypatch, "someone-else@example.com")
    await evaluate_alerts(db_session)
    assert await db_session.scalar(select(func.count()).select_from(AlertEvent)) == 1
    assert sent == []


@pytest.mark.asyncio
async def test_telegram_failure_keeps_the_in_app_notification(
    client, db_session, monkeypatch, telegram, caplog
):
    sent, state = telegram
    state["status"] = 502
    await seed_market(db_session)
    await crossing(client, db_session, monkeypatch, "owner@example.com")
    await evaluate_alerts(db_session)
    assert len(sent) == 1
    assert await db_session.scalar(select(func.count()).select_from(AlertEvent)) == 1
    assert "secret-token" not in caplog.text
