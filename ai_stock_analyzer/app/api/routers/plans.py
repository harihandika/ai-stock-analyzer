import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, func, select, update

from app.api.dependencies import get_current_active_user, get_db
from app.api.routers.monitoring import owned
from app.domain.models.models import DailyPrice, Stock, TechnicalIndicator, TradePlan
from app.domain.schemas.product import (
    PlanCalculation,
    PlanInput,
    PlanList,
    PlanResponse,
    PlanUpdate,
)
from app.services.levels import (
    LOOKBACK_SESSIONS,
    Bar,
    LevelsUnavailableError,
    plan_status,
    suggest_levels,
)
from app.services.market_metadata import as_utc, utcnow
from app.services.trade_plans import calculate_plan

router = APIRouter(prefix="/trade-plans", tags=["Trade plans"])

IDX_EXCHANGES = ("IDX", "JK", "JKT")


async def validate_instrument(db, data):
    stock = await db.get(Stock, data.ticker.upper())
    if not stock:
        raise HTTPException(404, "Saham belum terdaftar.")
    if stock.currency != data.currency:
        raise HTTPException(
            422, "Mata uang modal/rencana harus sama dengan instrumen; tidak ada konversi otomatis."
        )
    expected_lot = (
        100
        if stock.exchange in ("IDX", "JK", "JKT")
        else 1
        if stock.currency == "USD" and stock.exchange in ("NASDAQ", "NYSE", "NMS", "NYQ", "US")
        else None
    )
    if expected_lot is None or data.lot_size != expected_lot:
        raise HTTPException(
            422,
            "Aturan lot instrumen belum diketahui atau tidak sesuai; fractional share tidak didukung.",
        )
    return stock


async def latest_closes(db, tickers) -> dict:
    """{ticker: (tanggal, close, ema_50)} dari bar terakhir yang tersimpan."""
    if not tickers:
        return {}
    latest = (
        select(DailyPrice.stock_ticker, func.max(DailyPrice.trading_date).label("day"))
        .where(DailyPrice.stock_ticker.in_(set(tickers)))
        .group_by(DailyPrice.stock_ticker)
        .subquery()
    )
    rows = await db.execute(
        select(
            DailyPrice.stock_ticker,
            DailyPrice.trading_date,
            DailyPrice.close,
            TechnicalIndicator.ema_50,
        )
        .join(
            latest,
            and_(
                DailyPrice.stock_ticker == latest.c.stock_ticker,
                DailyPrice.trading_date == latest.c.day,
            ),
        )
        .outerjoin(
            TechnicalIndicator,
            and_(
                TechnicalIndicator.stock_ticker == DailyPrice.stock_ticker,
                TechnicalIndicator.trading_date == DailyPrice.trading_date,
            ),
        )
    )
    return {ticker: (day, close, ema) for ticker, day, close, ema in rows.all()}


def payload(plan, stock, latest=None):
    day, close, ema_50 = latest or (None, None, None)
    return {
        "id": str(plan.id),
        "ticker": plan.ticker,
        "version": plan.version,
        "details": plan.details,
        "versions": plan.versions,
        "data_revision": plan.data_revision,
        "needs_review": stock is None
        or not plan.data_revision
        or stock.data_revision != plan.data_revision,
        "created_at": as_utc(plan.created_at),
        "updated_at": as_utc(plan.updated_at),
        "status": plan_status((plan.details or {}).get("input") or {}, close, ema_50, day)
        if close is not None
        else None,
    }


@router.get("", response_model=PlanList)
async def list_plans(db=Depends(get_db), user=Depends(get_current_active_user)):
    rows = (
        await db.execute(
            select(TradePlan, Stock)
            .join(Stock, Stock.ticker == TradePlan.ticker)
            .where(TradePlan.user_id == user.id)
            .order_by(TradePlan.updated_at.desc())
            .limit(100)
        )
    ).all()
    latest = await latest_closes(db, [plan.ticker for plan, _ in rows])
    return {"data": [payload(p, s, latest.get(p.ticker)) for p, s in rows]}


@router.get("/levels")
async def levels(
    ticker: str = Query(min_length=1, max_length=20),
    db=Depends(get_db),
    user=Depends(get_current_active_user),
):
    """Saran entry/stop/target dari support-resistance dan ATR (deterministik, bukan AI)."""
    stock = await db.get(Stock, ticker.upper())
    if not stock:
        raise HTTPException(404, "Saham belum terdaftar.")
    rows = (
        await db.execute(
            select(DailyPrice.trading_date, DailyPrice.high, DailyPrice.low, DailyPrice.close)
            .where(DailyPrice.stock_ticker == stock.ticker)
            .order_by(DailyPrice.trading_date.desc())
            .limit(LOOKBACK_SESSIONS)
        )
    ).all()
    bars = [Bar(day, float(high), float(low), float(close)) for day, high, low, close in rows]
    bars.reverse()
    atr = None
    if bars:
        atr = await db.scalar(
            select(TechnicalIndicator.atr_14).where(
                TechnicalIndicator.stock_ticker == stock.ticker,
                TechnicalIndicator.trading_date == bars[-1].trading_date,
            )
        )
    try:
        result = suggest_levels(
            bars, float(atr) if atr is not None else None, stock.exchange in IDX_EXCHANGES
        )
    except LevelsUnavailableError as exc:
        raise HTTPException(422, str(exc)) from None
    return {
        "ticker": stock.ticker,
        "currency": stock.currency,
        "market_as_of": bars[-1].trading_date,
        "data_revision": stock.data_revision,
        **result,
    }


@router.post("/calculate")
async def calculate(
    data: PlanCalculation, db=Depends(get_db), user=Depends(get_current_active_user)
):
    await validate_instrument(db, data)
    return calculate_plan(data)


@router.post("", status_code=201, response_model=PlanResponse)
async def create(data: PlanInput, db=Depends(get_db), user=Depends(get_current_active_user)):
    stock = await validate_instrument(db, data)
    plan = TradePlan(
        user_id=user.id,
        ticker=stock.ticker,
        details={
            "input": data.model_dump(),
            "calculation": calculate_plan(data),
            "saved_at": utcnow().isoformat(),
        },
        data_revision=stock.data_revision,
    )
    db.add(plan)
    await db.commit()
    latest = await latest_closes(db, [stock.ticker])
    return payload(plan, stock, latest.get(stock.ticker))


@router.put("/{plan_id}", response_model=PlanResponse)
async def edit(
    plan_id: uuid.UUID, data: PlanUpdate, db=Depends(get_db), user=Depends(get_current_active_user)
):
    plan = await owned(db, TradePlan, plan_id, user)
    stock = await validate_instrument(db, data)
    if stock.ticker != plan.ticker:
        raise HTTPException(422, "Buat rencana baru untuk saham lain.")
    details = {
        "input": data.model_dump(exclude={"expected_version"}),
        "calculation": calculate_plan(data),
        "saved_at": utcnow().isoformat(),
    }
    result = await db.execute(
        update(TradePlan)
        .where(TradePlan.id == plan.id, TradePlan.version == data.expected_version)
        .values(
            version=data.expected_version + 1,
            details=details,
            versions=[
                *(plan.versions or []),
                {
                    "version": plan.version,
                    "details": plan.details,
                    "data_revision": plan.data_revision,
                },
            ],
            data_revision=stock.data_revision,
        )
        .execution_options(synchronize_session=False)
    )
    if not result.rowcount:
        raise HTTPException(409, "Rencana sudah berubah; muat versi terbaru sebelum mengedit.")
    await db.commit()
    await db.refresh(plan)
    latest = await latest_closes(db, [stock.ticker])
    return payload(plan, stock, latest.get(stock.ticker))


@router.delete("/{plan_id}", status_code=204)
async def delete_plan(
    plan_id: uuid.UUID, db=Depends(get_db), user=Depends(get_current_active_user)
):
    await db.delete(await owned(db, TradePlan, plan_id, user))
    await db.commit()
