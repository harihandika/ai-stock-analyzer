"""Permanent account deletion (right to erasure, UU 27/2022 tentang Pelindungan Data Pribadi).

Personal rows are removed explicitly instead of relying on database cascades: several legacy
foreign keys have no ON DELETE rule and SQLite does not enforce them by default.
Shared market data and cached AI analyses stay, but lose the link to the deleted account.
"""

import uuid

from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models.models import (
    AIAnalysis,
    AlertEvent,
    AlertRule,
    AnalysisJob,
    AnalysisRequest,
    BacktestRun,
    PasswordReset,
    RefreshToken,
    SavedFilter,
    TradePlan,
    User,
    Watchlist,
)

# Children before parents (alert events reference alert rules).
_PERSONAL_TABLES = (
    AlertEvent,
    AlertRule,
    SavedFilter,
    TradePlan,
    BacktestRun,
    PasswordReset,
    AnalysisJob,
    AnalysisRequest,
    Watchlist,
    RefreshToken,
)


async def delete_account(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(
        update(AIAnalysis)
        .where(AIAnalysis.analyzed_by == user_id)
        .values(analyzed_by=None)
        .execution_options(synchronize_session=False)
    )
    for model in _PERSONAL_TABLES:
        await db.execute(
            delete(model)
            .where(model.user_id == user_id)
            .execution_options(synchronize_session=False)
        )
    await db.execute(
        delete(User).where(User.id == user_id).execution_options(synchronize_session=False)
    )
