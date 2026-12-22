export interface MarketMetadata {
  source: string | null;
  currency: string | null;
  exchange: string | null;
  market_as_of: string | null;
  fetched_at: string | null;
  interval: string;
  price_adjustment?: string;
  data_state: "fresh" | "stale" | "unavailable" | "demo" | "unknown";
  data_revision: string | null;
  volume_adjustment?: string;
  session_timezone?: string | null;
  market_status?: "open" | "closed" | "unknown";
  expected_market_date?: string | null;
  publication_delay_minutes?: number | null;
}
export interface Quote {
  ticker: string;
  company_name: string;
  current_price: number | null;
  change_percent: number | null;
  metadata: MarketMetadata;
}
export interface Stock {
  ticker: string;
  company_name: string;
  currency: string | null;
  exchange: string | null;
  sector: string | null;
}
export interface Analysis {
  analysis_id: string | null;
  company_name: string;
  ai_recommendation: Signal | null;
  confidence_score: number | null;
  ai_summary: string | null;
  vpa_insight: string | null;
  generated_at: string | null;
  analysis_date: string | null;
  analysis_matches_data: boolean;
  supporting_factors: string[];
  opposing_factors: string[];
  limitations: string | null;
  horizon: string | null;
  metadata: MarketMetadata;
  input_context?: AIInputContext | null;
}

type Pct = number | null;
/** Ringkasan data yang dibaca AI (backend app/services/ai_context.py). */
export interface AIInputContext {
  as_of: string;
  close: number;
  returns_pct?: Record<string, Pct>;
  range_52w?: {
    sessions_available: number;
    high: number;
    low: number;
    position_pct: Pct;
  };
  volume?: { last: number; avg_20_sesi: Pct; ratio_vs_avg_20: Pct };
  trend?: {
    close_vs_ema_20_pct?: Pct;
    close_vs_ema_50_pct?: Pct;
    close_vs_ema_200_pct?: Pct;
    ema50_vs_ema200?: "Uptrend" | "Downtrend" | null;
  };
  momentum?: {
    rsi_14?: Pct;
    rsi_14_5_sesi_lalu?: Pct;
    macd_histogram?: Pct;
    macd_cross_10_sesi?: { type: "bullish" | "bearish"; sessions_ago: number } | null;
  };
  volatility?: { atr_14: Pct; atr_pct_of_close: Pct };
  obv_20_sesi?: string | null;
  levels?: {
    unavailable?: string;
    nearest_support?: { price: number } | null;
    nearest_resistance?: { price: number } | null;
    suggested_stop?: number;
    suggested_target?: number;
    reward_risk?: Pct;
  };
  benchmark?: {
    name: string;
    unavailable?: string;
    as_of?: string;
    same_session_as_stock?: boolean;
    returns_pct?: Record<string, Pct>;
    stock_minus_index_return_pct?: Record<string, Pct>;
    ema50_vs_ema200?: "Uptrend" | "Downtrend" | null;
  } | null;
}
export function formatPrice(
  value: number | string | null | undefined,
  currency?: string | null,
) {
  if (value == null || !Number.isFinite(Number(value))) return "Belum tersedia";
  if (!currency)
    return (
      Number(value).toLocaleString("id-ID") + " (mata uang belum terverifikasi)"
    );
  // IDX quotes trade in whole rupiah; adjusted history can be fractional, so round for display.
  return new Intl.NumberFormat("id-ID", {
    style: "currency",
    currency,
    minimumFractionDigits: currency === "IDR" ? 0 : 2,
    maximumFractionDigits: currency === "IDR" ? 0 : 4,
  }).format(Number(value));
}

/** Plain number in Indonesian notation (1.234,56). */
export function formatNumber(
  value: number | string | null | undefined,
  digits = 2,
) {
  if (value == null || !Number.isFinite(Number(value))) return "Belum tersedia";
  return Number(value).toLocaleString("id-ID", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

/** Percentage with Indonesian decimals; signed adds an explicit + for gains. */
export function formatPercent(
  value: number | string | null | undefined,
  digits = 2,
  signed = false,
) {
  if (value == null || !Number.isFinite(Number(value))) return "Belum tersedia";
  const n = Number(value);
  return (signed && n > 0 ? "+" : "") + formatNumber(n, digits) + "%";
}

/** Tanggal bursa tanpa jam: ditampilkan apa adanya, tidak digeser zona waktu browser. */
/** Harga BEI terdekat yang sesuai fraksi (sama dengan `tick_size` di backend). */
export function toIdxTick(price: number): number {
  const tick =
    price < 200 ? 1 : price < 500 ? 2 : price < 2000 ? 5 : price < 5000 ? 10 : 25;
  return Math.round(price / tick) * tick;
}

export function formatSessionDate(value: string) {
  return new Date(value + "T00:00:00Z").toLocaleDateString("id-ID", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

export type Signal = "BUY" | "HOLD" | "WAIT" | "SELL";
/** Text colour per AI signal; the same on every page. */
export const SIGNAL_TONE: Record<Signal, string> = {
  BUY: "text-emerald-400",
  SELL: "text-rose-400",
  HOLD: "text-amber-300",
  WAIT: "text-amber-300",
};

/** Text colour for a price change: green up, red down, neutral otherwise. */
export function changeTone(value: number | null | undefined) {
  if (value == null || !Number.isFinite(value) || value === 0)
    return "text-slate-300";
  return value > 0 ? "text-emerald-400" : "text-rose-400";
}
