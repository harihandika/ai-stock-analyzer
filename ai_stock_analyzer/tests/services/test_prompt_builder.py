import json

from app.services.prompt_builder import build_analysis_prompt


def test_build_analysis_prompt_sends_context_as_compact_json():
    context = {
        "ticker": "BBCA.JK",
        "as_of": "2026-07-10",
        "close": 1000.0,
        "trend": {"ema50_vs_ema200": "Uptrend"},
        "benchmark": {"name": "IHSG", "stock_minus_index_return_pct": {"20_sesi": 3.5}},
        "recent_sessions": [{"date": "2026-07-10", "vpa": ["Stopping Volume"]}],
    }

    system, user = build_analysis_prompt("BBCA.JK", context)

    assert json.loads(user) == context
    # The model is told how to read the new fields and must cite numbers from them.
    for field in (
        "range_52w",
        "ratio_vs_avg_20",
        "macd",
        "atr_pct_of_close",
        "benchmark",
        "levels",
    ):
        assert field.lower() in system.lower()
    assert "must cite at least one concrete number" in system
    assert "'BUY', 'HOLD', 'WAIT', 'SELL'" in system
