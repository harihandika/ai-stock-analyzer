"use client";
import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AppLayout } from "@/components/layout/AppLayout";
import { Card, CardContent } from "@/components/ui/Card";
import { apiClient, errorMessage } from "@/services/api";
import {
  changeTone,
  formatNumber,
  formatPercent,
  formatPrice,
  SIGNAL_TONE,
  Signal,
} from "@/services/market";

interface Outcome {
  sessions: number;
  exit_date: string;
  return_pct: number;
  index_return_pct: number | null;
  excess_pct: number | null;
  hit: boolean | null;
}
interface TrackSignal {
  analysis_id: string;
  ticker: string;
  company_name: string;
  currency: string | null;
  recommendation: Signal;
  confidence_score: number | null;
  analysis_date: string;
  benchmark: string | null;
  entry_date: string | null;
  entry_price: number | null;
  sessions_elapsed: number;
  latest: Outcome | null;
  outcomes: Outcome[];
}
interface Horizon {
  sessions: number;
  evaluated: number;
  avg_return_pct: number | null;
  up_pct: number | null;
  hit_pct: number | null;
  avg_excess_pct: number | null;
}
interface TrackRecord {
  horizons: number[];
  min_sample: number;
  analyses: number;
  signals: number;
  prompt_versions: string[];
  summary: { recommendation: Signal; signals: number; horizons: Horizon[] }[];
  data: TrackSignal[];
  pagination: { page: number; total: number; total_pages: number };
}

const SIGNAL_NOTE: Record<Signal, string> = {
  BUY: "tepat bila harga naik",
  SELL: "tepat bila harga turun",
  HOLD: "pembanding",
  WAIT: "pembanding",
};
const controlBase = "min-h-11 rounded border px-3 py-2";
const controlClass = controlBase + " border-slate-600 bg-slate-900";
const activeControlClass = controlBase + " border-sky-400 bg-sky-900 font-semibold";

/** Di dalam tabel "—" lebih ringkas daripada "Belum tersedia". */
function Pct({ value, digits = 2 }: { value: number | null | undefined; digits?: number }) {
  return value == null ? (
    <span className="text-slate-400">—</span>
  ) : (
    <span className={changeTone(value)}>{formatPercent(value, digits, true)}</span>
  );
}

function shortDate(value: string) {
  // Tanggal bursa tanpa jam: tampilkan apa adanya, jangan digeser zona waktu browser.
  return new Date(value + "T00:00:00Z").toLocaleDateString("id-ID", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

function Verdict({ record, sessions }: { record: TrackRecord; sessions: number }) {
  const buy = record.summary
    .find((s) => s.recommendation === "BUY")
    ?.horizons.find((h) => h.sessions === sessions);
  const evaluated = record.summary.reduce(
    (total, s) =>
      total + (s.horizons.find((h) => h.sessions === sessions)?.evaluated || 0),
    0,
  );
  if (!evaluated)
    return (
      <p role="status">
        Belum ada sinyal yang genap {sessions} sesi, jadi belum ada yang bisa dinilai.
        Perkembangan sementaranya ada di daftar di bawah.
      </p>
    );
  if (!buy?.evaluated)
    return <p role="status">Belum ada sinyal BUY yang genap {sessions} sesi.</p>;
  return (
    <div role="status" className="space-y-1">
      <p>
        {buy.evaluated} sinyal BUY sudah genap {sessions} sesi: {formatNumber(buy.hit_pct, 0)}%
        naik, rata-rata <Pct value={buy.avg_return_pct} />
        {buy.avg_excess_pct != null && (
          <>
            , selisih terhadap indeks <Pct value={buy.avg_excess_pct} />
          </>
        )}
        .
      </p>
      {buy.evaluated < record.min_sample && (
        <p className="text-amber-300">
          Sampelnya masih kecil (di bawah {record.min_sample}). Angka ini masih mudah berubah
          karena kebetulan; jangan dijadikan dasar menambah modal.
        </p>
      )}
    </div>
  );
}

function SummaryTable({ record, sessions }: { record: TrackRecord; sessions: number }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <caption className="sr-only">Hasil per sinyal setelah {sessions} sesi</caption>
        <thead className="text-slate-400">
          <tr className="border-b border-slate-700">
            <th scope="col" className="py-2 pr-2 font-medium">Sinyal</th>
            <th scope="col" className="p-2 text-right font-medium">Dinilai</th>
            <th scope="col" className="p-2 text-right font-medium">Tepat</th>
            <th scope="col" className="py-2 pl-2 text-right font-medium">Return</th>
            <th scope="col" className="hidden py-2 pl-2 text-right font-medium sm:table-cell">
              vs indeks
            </th>
          </tr>
        </thead>
        <tbody>
          {record.summary.map((row) => {
            const h = row.horizons.find((x) => x.sessions === sessions);
            return (
              <tr key={row.recommendation} className="border-b border-slate-800 last:border-0">
                <th scope="row" className="py-3 pr-2 font-normal">
                  <strong className={SIGNAL_TONE[row.recommendation]}>
                    {row.recommendation}
                  </strong>
                  <span className="block text-xs text-slate-400">
                    {SIGNAL_NOTE[row.recommendation]}
                  </span>
                </th>
                <td className="p-2 text-right tabular-nums">
                  {h?.evaluated || 0}
                  <span className="text-slate-400">/{row.signals}</span>
                </td>
                <td className="p-2 text-right tabular-nums">
                  {h?.hit_pct == null ? (
                    <span className="text-slate-400">—</span>
                  ) : (
                    formatNumber(h.hit_pct, 0) + "%"
                  )}
                </td>
                <td className="py-2 pl-2 text-right tabular-nums">
                  <Pct value={h?.avg_return_pct} />
                  {/* Layar sempit: kolom indeks pindah ke bawah return agar tidak terpotong. */}
                  <span className="block text-xs text-slate-400 sm:hidden">
                    vs indeks <Pct value={h?.avg_excess_pct} />
                  </span>
                </td>
                <td className="hidden py-2 pl-2 text-right tabular-nums sm:table-cell">
                  <Pct value={h?.avg_excess_pct} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function SignalRow({ signal, sessions }: { signal: TrackSignal; sessions: number }) {
  const final = signal.outcomes.find((o) => o.sessions === sessions);
  const shown = final || signal.latest;
  return (
    <li className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 border-b border-slate-800 py-3 last:border-0">
      <div className="min-w-0">
        <Link
          href={"/stock/" + encodeURIComponent(signal.ticker)}
          className="font-semibold text-sky-300"
        >
          {signal.ticker}
        </Link>{" "}
        <strong className={SIGNAL_TONE[signal.recommendation]}>{signal.recommendation}</strong>
        {signal.confidence_score != null && (
          <span className="text-sm text-slate-400"> · skor {signal.confidence_score}%</span>
        )}
        <p className="text-sm text-slate-400">
          {signal.entry_date
            ? `Data ${shortDate(signal.analysis_date)} · masuk ${shortDate(signal.entry_date)} di ${formatPrice(signal.entry_price, signal.currency)}`
            : `Data ${shortDate(signal.analysis_date)} · menunggu pembukaan sesi berikutnya`}
        </p>
      </div>
      <div className="text-right text-sm tabular-nums">
        {shown ? (
          <>
            <p className="text-base"><Pct value={shown.return_pct} /></p>
            {shown.excess_pct != null && (
              <p className="text-slate-400">
                vs {signal.benchmark} <Pct value={shown.excess_pct} />
              </p>
            )}
          </>
        ) : (
          <p className="text-slate-400">—</p>
        )}
        <p className="text-xs text-slate-400">
          {final
            ? final.hit == null
              ? `genap ${sessions} sesi`
              : final.hit
                ? "tepat"
                : "meleset"
            : signal.entry_date
              ? `sementara, sesi ${signal.sessions_elapsed}/${sessions}`
              : "belum mulai"}
        </p>
      </div>
    </li>
  );
}

function TrackRecordView({ ticker }: { ticker: string }) {
  const [record, setRecord] = useState<TrackRecord | null>(null);
  const [error, setError] = useState("");
  const [sessions, setSessions] = useState(5);
  const [version, setVersion] = useState("");
  const [signal, setSignal] = useState("");
  const [page, setPage] = useState(1);

  useEffect(() => {
    const controller = new AbortController();
    apiClient
      .get<TrackRecord>("/track-record", {
        signal: controller.signal,
        params: {
          page,
          ...(ticker && { ticker }),
          ...(version && { prompt_version: version }),
          ...(signal && { recommendation: signal }),
        },
      })
      .then((response) => {
        if (controller.signal.aborted) return;
        setRecord(response.data);
        setError("");
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(errorMessage(e));
      });
    return () => controller.abort();
  }, [ticker, version, signal, page]);

  if (!record)
    return error ? <p role="alert">{error}</p> : <p role="status">Memuat rekam jejak…</p>;
  if (!record.signals && !version)
    return (
      <Card>
        <CardContent className="space-y-3">
          <p>
            Belum ada analisis AI {ticker ? "untuk " + ticker : "yang tersimpan"}. Buka halaman
            saham dan jalankan analisis; hasilnya otomatis dicatat di sini.
          </p>
          <Link className="text-sky-300" href={ticker ? "/stock/" + encodeURIComponent(ticker) : "/dashboard"}>
            {ticker ? "Buka " + ticker : "Buka dashboard"}
          </Link>
        </CardContent>
      </Card>
    );
  return (
    <div className="space-y-6">
      {error && <p role="alert">{error}</p>}
      <div className="flex flex-wrap items-end gap-4">
        <div role="group" aria-label="Dinilai setelah" className="flex gap-2">
          {record.horizons.map((n) => (
            <button
              key={n}
              type="button"
              aria-pressed={sessions === n}
              onClick={() => setSessions(n)}
              className={sessions === n ? activeControlClass : controlClass}
            >
              {n} sesi
            </button>
          ))}
        </div>
        {record.prompt_versions.length > 1 && (
          <label className="text-sm">
            <span className="block text-slate-400">Versi prompt AI</span>
            <select
              value={version}
              onChange={(e) => {
                setVersion(e.target.value);
                setPage(1);
              }}
              className={controlClass}
            >
              <option value="">Semua versi</option>
              {record.prompt_versions.map((v) => (
                <option key={v} value={v}>{v}</option>
              ))}
            </select>
          </label>
        )}
      </div>

      <Card>
        <CardContent className="space-y-4">
          <Verdict record={record} sessions={sessions} />
          <SummaryTable record={record} sessions={sessions} />
          <details className="text-sm">
            <summary className="cursor-pointer text-sky-300">Cara menghitung</summary>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-slate-300">
              <li>
                Masuk di harga pembukaan sesi pertama setelah analisis dibuat, keluar di
                penutupan sesi ke-5, ke-10, atau ke-20.
              </li>
              <li>
                Selisih vs indeks: return saham dikurangi return indeks (IHSG untuk saham BEI)
                pada tanggal yang sama.
              </li>
              <li>
                HOLD dan WAIT bukan tebakan arah, jadi tidak dinilai tepat atau meleset. Kalau
                BUY tidak lebih baik dari WAIT, sinyalnya belum membantu.
              </li>
              <li>
                Analisis berulang untuk saham dan sesi masuk yang sama dihitung sekali, memakai
                yang terakhir ({record.analyses} analisis menjadi {record.signals} sinyal).
              </li>
              <li>
                Belum termasuk biaya beli, biaya jual, dan selisih harga eksekusi. Hasil masa
                lalu tidak menjamin hasil berikutnya.
              </li>
            </ul>
          </details>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-xl font-semibold">Daftar sinyal</h2>
            <select
              aria-label="Saring sinyal"
              value={signal}
              onChange={(e) => {
                setSignal(e.target.value);
                setPage(1);
              }}
              className={controlClass}
            >
              <option value="">Semua sinyal</option>
              {record.summary.map((s) => (
                <option key={s.recommendation} value={s.recommendation}>
                  {s.recommendation} ({s.signals})
                </option>
              ))}
            </select>
          </div>
          {record.data.length ? (
            <ul>
              {record.data.map((s) => (
                <SignalRow key={s.analysis_id} signal={s} sessions={sessions} />
              ))}
            </ul>
          ) : (
            <p>Tidak ada sinyal untuk saringan ini.</p>
          )}
          {record.pagination.total_pages > 1 && (
            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                className={controlClass + " disabled:opacity-50"}
                disabled={page === 1}
                onClick={() => setPage((v) => v - 1)}
              >
                Sebelumnya
              </button>
              <span>
                Halaman {page} / {record.pagination.total_pages}
              </span>
              <button
                type="button"
                className={controlClass + " disabled:opacity-50"}
                disabled={page >= record.pagination.total_pages}
                onClick={() => setPage((v) => v + 1)}
              >
                Berikutnya
              </button>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function Content() {
  const ticker = (useSearchParams().get("ticker") || "").trim().toUpperCase();
  return (
    <AppLayout>
      <div className="mx-auto max-w-4xl space-y-6 pb-12">
        <div className="space-y-2">
          <h1 className="text-3xl font-bold">Rekam jejak AI</h1>
          <p className="text-slate-300">
            Apa yang terjadi pada harga setelah setiap sinyal AI, dibandingkan dengan indeks.
          </p>
          {ticker && (
            <p>
              Hanya {ticker}.{" "}
              <Link className="text-sky-300" href="/track-record">
                Tampilkan semua saham
              </Link>
            </p>
          )}
        </div>
        <TrackRecordView key={ticker} ticker={ticker} />
      </div>
    </AppLayout>
  );
}

export default function TrackRecordPage() {
  return (
    <Suspense fallback={<p role="status">Memuat rekam jejak…</p>}>
      <Content />
    </Suspense>
  );
}
