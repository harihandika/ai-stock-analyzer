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
  ai_recommendation: "BUY" | "HOLD" | "WAIT" | "SELL" | null;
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

/** Text colour for a price change: green up, red down, neutral otherwise. */
export function changeTone(value: number | null | undefined) {
  if (value == null || !Number.isFinite(value) || value === 0)
    return "text-slate-300";
  return value > 0 ? "text-emerald-400" : "text-rose-400";
}
