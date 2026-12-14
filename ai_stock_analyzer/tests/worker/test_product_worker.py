"""The long-running worker survives transient failures such as a locked SQLite database."""

import pytest
from sqlalchemy.exc import OperationalError

from app.worker import product_worker


class _FakeEngine:
    async def dispose(self):
        return None


class _Stop(BaseException):
    """Ends the infinite worker loop in the test without being caught as an Exception."""


@pytest.mark.asyncio
async def test_worker_keeps_running_after_transient_database_error(monkeypatch):
    calls = []

    async def fake_tick(auto_sync, next_sync_check):
        calls.append(auto_sync)
        if len(calls) == 1:
            raise OperationalError("UPDATE analysis_jobs", {}, Exception("database is locked"))
        if len(calls) == 2:
            return True, next_sync_check
        raise _Stop()

    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(product_worker, "_tick", fake_tick)
    monkeypatch.setattr(product_worker.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(product_worker, "engine", _FakeEngine())

    with pytest.raises(_Stop):
        await product_worker.main(auto_sync=False)

    assert len(calls) == 3  # gagal, lalu tetap lanjut ke putaran berikutnya
    assert sleeps[0] == product_worker.ERROR_BACKOFF_SECONDS


@pytest.mark.asyncio
async def test_worker_once_mode_still_reports_errors(monkeypatch):
    async def failing_tick(auto_sync, next_sync_check):
        raise OperationalError("SELECT 1", {}, Exception("database is locked"))

    monkeypatch.setattr(product_worker, "_tick", failing_tick)
    monkeypatch.setattr(product_worker, "engine", _FakeEngine())

    with pytest.raises(OperationalError):
        await product_worker.main(once=True, auto_sync=False)
