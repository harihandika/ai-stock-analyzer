"""Validated, revisioned analysis results. Database results are the shared cache."""

from pydantic import ValidationError
from sqlalchemy import select

from app.core.errors import AnalysisError
from app.domain.models.models import AIAnalysis, Stock
from app.domain.schemas.analysis import ModelAnalysis
from app.infrastructure.ai_client import ai_identity
from app.infrastructure.ai_client import call_analysis_model as call_claude_sonnet
from app.services.ai_context import (
    benchmark_session,
    build_context,
    display_summary,
    load_inputs,
)
from app.services.market_metadata import as_utc, utcnow
from app.services.prompt_builder import build_analysis_prompt

# Naikkan bila prompt berubah: cache analisis dan sidik jari job memakai nilai ini.
PROMPT_VERSION = "technical-r1-v4"


def result_payload(record, *, cached=False):
    return {
        **(record.details or {}),
        "id": str(record.id),
        "ticker": record.stock_ticker,
        "recommendation": record.recommendation,
        "confidence_score": record.confidence_score,
        "ai_summary": record.ai_summary,
        "vpa_insight": record.vpa_insight,
        "analysis_date": record.analysis_date.isoformat(),
        "generated_at": as_utc(record.generated_at).isoformat(),
        "data_revision": record.data_revision,
        "model_name": record.model_name,
        "provider_name": record.provider_name,
        "actual_model_name": record.actual_model_name,
        "prompt_version": record.prompt_version,
        "provenance": record.provenance,
        "cached": cached,
    }


async def cached_analysis(db, ticker, revision):
    if not revision:
        return None
    record = (
        await db.execute(
            select(AIAnalysis)
            .where(
                AIAnalysis.stock_ticker == ticker,
                AIAnalysis.data_revision == revision,
                AIAnalysis.model_name == ai_identity()[1],
                AIAnalysis.provider_name == ai_identity()[0],
                AIAnalysis.prompt_version == PROMPT_VERSION,
                AIAnalysis.provenance == "real",
            )
            .order_by(AIAnalysis.generated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if record is None:
        return None
    # Data indeks (mis. IHSG) yang datang setelah analisis dibuat adalah input baru.
    available = await benchmark_session(db, await db.get(Stock, ticker))
    benchmark = ((record.details or {}).get("input_context") or {}).get("benchmark") or {}
    if available is not None and (benchmark.get("as_of") or "") < available.isoformat():
        return None
    return record


async def run_ai_analysis(ticker, db, analyzed_by=None, *, commit=True):
    stock = await db.get(Stock, ticker)
    if not stock or not stock.data_revision or not stock.market_source:
        raise AnalysisError(
            "DATA_UNVERIFIED",
            "Sinkronkan data pasar sebelum menjalankan AI.",
            status=409,
            stage="data",
        )
    cached = await cached_analysis(db, ticker, stock.data_revision)
    if cached:
        return result_payload(cached, cached=True)
    prices, techs = await load_inputs(db, ticker)
    if (
        len(prices) < 5
        or not techs
        or techs[-1].trading_date != prices[-1].trading_date
        or techs[-1].rsi_14 is None
        or techs[-1].ema_50 is None
    ):
        raise AnalysisError(
            "DATA_INSUFFICIENT",
            "Data harga/indikator belum cukup atau tidak selaras.",
            status=409,
            stage="data",
        )
    revision = stock.data_revision
    input_metadata = {
        "source": stock.market_source,
        "currency": stock.currency,
        "exchange": stock.exchange,
        "price_adjustment": stock.price_adjustment,
        "volume_adjustment": stock.volume_adjustment,
    }
    latest = techs[-1]
    context = await build_context(db, stock, prices, techs)
    system, prompt = build_analysis_prompt(ticker, context)
    raw = await call_claude_sonnet(system, prompt)
    try:
        validated = ModelAnalysis.model_validate(raw)
    except ValidationError as exc:
        raise AnalysisError(
            "AI_INVALID_RESPONSE", "Respons AI tidak memenuhi kontrak analisis."
        ) from exc
    # Do not label a result against a newer data revision if sync happened during the call.
    await db.refresh(stock)
    if stock.data_revision != revision:
        raise AnalysisError(
            "DATA_CHANGED", "Data berubah selama analisis. Silakan jalankan ulang.", status=409
        )
    record = AIAnalysis(
        stock_ticker=ticker,
        analysis_date=latest.trading_date,
        ai_summary=validated.summary or validated.vpa_insight,
        vpa_insight=validated.vpa_insight,
        recommendation=validated.recommendation,
        confidence_score=round(validated.confidence_score * 100),
        wyckoff_phase_ai=validated.wyckoff_phase,
        tokens_used=validated.tokens_used,
        analyzed_by=analyzed_by,
        generated_at=utcnow(),
        provenance="real",
        data_revision=revision,
        model_name=ai_identity()[1],
        provider_name=ai_identity()[0],
        actual_model_name=raw.get("_model_name", ai_identity()[1]),
        prompt_version=PROMPT_VERSION,
        details={
            **validated.model_dump(exclude={"confidence_score", "recommendation"}),
            "input_metadata": input_metadata,
            "input_context": display_summary(context),
        },
    )
    db.add(record)
    await db.flush()
    if commit:
        await db.commit()
    return result_payload(record)
