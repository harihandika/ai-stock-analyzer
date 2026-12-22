import { AIInputContext, formatNumber, formatPercent } from "@/services/market";

/** Angka kecil di sini: "—" lebih ringkas dari "Belum tersedia" di dalam tabel. */
function pct(value: number | null | undefined, signed = true) {
  return value == null ? "—" : formatPercent(value, 2, signed);
}
function num(value: number | null | undefined, digits = 0) {
  return value == null ? "—" : formatNumber(value, digits);
}

const CROSS: Record<string, string> = {
  bullish: "MACD memotong ke atas",
  bearish: "MACD memotong ke bawah",
};

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="py-1.5 border-b border-slate-800 last:border-0">
      <dt className="text-xs text-slate-400">{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

/** Data teknikal yang dibaca AI, agar setiap faktor di atas bisa diperiksa ulang. */
export function AIInputSummary({ context }: { context: AIInputContext }) {
  const r = context.returns_pct || {};
  const year = context.range_52w;
  const trend = context.trend || {};
  const mom = context.momentum || {};
  const levels = context.levels;
  const bench = context.benchmark;
  const cross = mom.macd_cross_10_sesi;
  return (
    <details className="text-sm">
      <summary className="cursor-pointer text-sky-300">
        Data yang dibaca AI (sesi {context.as_of})
      </summary>
      <dl className="mt-2">
        <Row label="Return">
          5 sesi {pct(r["5_sesi"])} · 20 sesi {pct(r["20_sesi"])} · 60 sesi{" "}
          {pct(r["60_sesi"])} · 1 tahun {pct(r["250_sesi"])}
        </Row>
        {year && (
          <Row label="Rentang 52 minggu">
            {num(year.low)}–{num(year.high)} · posisi{" "}
            {year.position_pct == null ? "—" : formatNumber(year.position_pct, 0) + "%"}
            {year.sessions_available < 250 &&
              ` (baru ${year.sessions_available} sesi histori)`}
          </Row>
        )}
        {context.volume && (
          <Row label="Volume">
            {num(context.volume.last)} ·{" "}
            {context.volume.ratio_vs_avg_20 == null
              ? "rata-rata 20 sesi belum cukup"
              : formatNumber(context.volume.ratio_vs_avg_20, 2) + "× rata-rata 20 sesi"}
          </Row>
        )}
        <Row label="Tren">
          vs EMA20 {pct(trend.close_vs_ema_20_pct)} · EMA50 {pct(trend.close_vs_ema_50_pct)} ·
          EMA200 {pct(trend.close_vs_ema_200_pct)}
          {trend.ema50_vs_ema200 &&
            ` · ${trend.ema50_vs_ema200 === "Uptrend" ? "EMA50 di atas EMA200" : "EMA50 di bawah EMA200"}`}
        </Row>
        <Row label="Momentum">
          RSI {num(mom.rsi_14, 1)} (5 sesi lalu {num(mom.rsi_14_5_sesi_lalu, 1)}) · histogram
          MACD {num(mom.macd_histogram, 2)}
          {cross &&
            ` · ${CROSS[cross.type]} ${cross.sessions_ago === 0 ? "di sesi terakhir" : cross.sessions_ago + " sesi lalu"}`}
        </Row>
        <Row label="Volatilitas">
          ATR {num(context.volatility?.atr_14, 2)} (
          {pct(context.volatility?.atr_pct_of_close, false)} dari harga) · OBV 20 sesi{" "}
          {context.obv_20_sesi || "—"}
        </Row>
        {levels && (
          <Row label="Level">
            {levels.unavailable ? (
              levels.unavailable
            ) : (
              <>
                Support {num(levels.nearest_support?.price)} · resistance{" "}
                {num(levels.nearest_resistance?.price)} · stop {num(levels.suggested_stop)} ·
                target {num(levels.suggested_target)} · R/R {num(levels.reward_risk, 2)}
                <span className="block text-xs text-slate-400">
                  Dihitung otomatis dari swing high/low dan ATR, bukan oleh AI.
                </span>
              </>
            )}
          </Row>
        )}
        {bench && (
          <Row label={bench.name}>
            {bench.unavailable ? (
              <span className="text-amber-300">{bench.unavailable}</span>
            ) : (
              <>
                20 sesi {pct(bench.returns_pct?.["20_sesi"])} · 60 sesi{" "}
                {pct(bench.returns_pct?.["60_sesi"])} · selisih saham vs indeks (20 sesi){" "}
                {pct(bench.stock_minus_index_return_pct?.["20_sesi"])}
                {bench.ema50_vs_ema200 &&
                  ` · ${bench.ema50_vs_ema200 === "Uptrend" ? "pasar uptrend" : "pasar downtrend"}`}
                {!bench.same_session_as_stock && (
                  <span className="block text-xs text-amber-300">
                    Data indeks per {bench.as_of}, berbeda dari sesi saham.
                  </span>
                )}
              </>
            )}
          </Row>
        )}
      </dl>
    </details>
  );
}
