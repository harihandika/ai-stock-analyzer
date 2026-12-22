"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { AppLayout } from "@/components/layout/AppLayout";
import { Card, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { DataStatus } from "@/components/stock/DataStatus";
import { apiClient, errorMessage, getUserQuota } from "@/services/api";
import {
  Quote,
  Stock,
  Signal,
  SIGNAL_TONE,
  changeTone,
  formatPercent,
  formatPrice,
  formatSessionDate,
} from "@/services/market";
interface WatchlistSignal {
  recommendation: Signal;
  confidence_score: number | null;
  analysis_date: string;
  sessions_since: number;
}
interface Item {
  id: string;
  stock_ticker: string;
  company_name: string;
  notes: string | null;
  currency: string | null;
  exchange: string | null;
  signal: WatchlistSignal | null;
}
interface AutoStatus {
  auto_analysis_limit: number;
  quota_limit: number | null;
  quota_remaining: number | null;
}
/** Batas yang benar-benar berlaku: pilihan otomatis, dibatasi kuota harian akun. */
function AutoAnalysisLine({ status }: { status: AutoStatus }) {
  const { auto_analysis_limit: auto, quota_limit: quota } = status;
  const limit = quota === null ? auto : Math.min(auto, quota);
  return (
    <p className="text-sm text-slate-400">
      Analisis AI otomatis:{" "}
      {auto ? `maksimal ${limit} saham per hari` : "mati"} ·{" "}
      <Link className="underline" href="/settings">
        {auto ? "Ubah" : "Nyalakan di Pengaturan"}
      </Link>
      {auto > 0 && quota !== null && (
        <span
          className={
            "block " + (status.quota_remaining === 0 ? "text-amber-300" : "")
          }
        >
          {status.quota_remaining === 0
            ? "Kuota analisis hari ini sudah habis; dilanjutkan besok."
            : `Akun Gratis dibatasi ${quota} analisis per hari, termasuk yang manual.`}
        </span>
      )}
    </p>
  );
}
const SIGNALS: Signal[] = ["BUY", "HOLD", "WAIT", "SELL"];
const NOT_ANALYSED = "none";
const selectClass =
  "mt-1 block min-h-11 w-full rounded bg-slate-900 p-2 text-base text-white";
/** Sinyal lebih tua dari horizon terpendeknya (5 sesi) ditandai perlu dianalisis ulang. */
const OLD_SIGNAL_SESSIONS = 5;

function SignalLabel({ signal }: { signal: WatchlistSignal | null }) {
  if (!signal) return <p className="text-sm text-slate-400">Belum dianalisis AI</p>;
  const old = signal.sessions_since > OLD_SIGNAL_SESSIONS;
  return (
    <p className="text-sm text-slate-400">
      Sinyal AI:{" "}
      <strong className={"text-base " + SIGNAL_TONE[signal.recommendation]}>
        {signal.recommendation}
      </strong>
      {signal.confidence_score != null && ` · skor ${signal.confidence_score}%`}
      <span className={"block " + (old ? "text-amber-300" : "")}>
        Data {formatSessionDate(signal.analysis_date)}
        {signal.sessions_since === 0
          ? " (sesi terakhir)"
          : ` (${signal.sessions_since} sesi lalu${old ? ", perlu dianalisis ulang" : ""})`}
      </span>
    </p>
  );
}

export default function WatchlistPage() {
  const [items, setItems] = useState<Item[]>([]);
  const [quotes, setQuotes] = useState<Record<string, Quote>>({});
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [exchange, setExchange] = useState("");
  const [signal, setSignal] = useState("");
  const [auto, setAuto] = useState<AutoStatus | null>(null);
  const [sort, setSort] = useState("name");
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Stock[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [dialogError, setDialogError] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const load = useCallback((signal?: AbortSignal) => {
    return apiClient
      .get<Item[]>("/stocks/watchlist", { signal })
      .then(async (response) => {
        if (signal?.aborted) return;
        setItems(response.data);
        setError("");
        setNotes(
          Object.fromEntries(
            response.data.map((i) => [i.stock_ticker, i.notes || ""]),
          ),
        );
        const values = await Promise.allSettled(
          response.data.map(
            async (i) =>
              (
                await apiClient.get<Quote>(
                  "/stocks/" + encodeURIComponent(i.stock_ticker) + "/price",
                  { signal },
                )
              ).data,
          ),
        );
        if (signal?.aborted) return;
        setQuotes((previous) => ({
          ...previous,
          ...Object.fromEntries(
            values.flatMap((v) =>
              v.status === "fulfilled" ? [[v.value.ticker, v.value]] : [],
            ),
          ),
        }));
        if (values.some((v) => v.status === "rejected"))
          setError(
            "Sebagian harga gagal diperbarui; data terakhir yang tersedia tetap ditampilkan.",
          );
      })
      .catch((e) => {
        if (!signal?.aborted) setError(errorMessage(e));
      })
      .finally(() => {
        if (!signal?.aborted) setLoading(false);
      });
  }, []);
  useEffect(() => {
    const c = new AbortController();
    void load(c.signal);
    // Keterangan tambahan saja: bila gagal dimuat, barisnya tidak ditampilkan.
    getUserQuota()
      .then((r) => {
        if (!c.signal.aborted) setAuto(r.data);
      })
      .catch(() => undefined);
    return () => c.abort();
  }, [load]);
  useEffect(() => {
    const c = new AbortController();
    const timer = setTimeout(async () => {
      if (query.trim().length < 2) {
        setResults([]);
        return;
      }
      try {
        const r = await apiClient.get("/stocks", {
          params: { q: query, per_page: 10 },
          signal: c.signal,
        });
        if (!c.signal.aborted) setResults(r.data.data);
      } catch (e) {
        if (!c.signal.aborted) setDialogError(errorMessage(e));
      }
    }, 300);
    return () => {
      clearTimeout(timer);
      c.abort();
    };
  }, [query]);
  const add = async (stock: Stock) => {
    setBusy(true);
    setDialogError("");
    try {
      await apiClient.post("/stocks/watchlist", { ticker: stock.ticker });
      dialog.current?.close();
      setQuery("");
      await load();
    } catch (e) {
      setDialogError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const remove = async (ticker: string) => {
    if (!window.confirm("Hapus " + ticker + " dari watchlist?")) return;
    setBusy(true);
    try {
      await apiClient.delete("/stocks/watchlist/" + encodeURIComponent(ticker));
      setItems((prev) => prev.filter((i) => i.stock_ticker !== ticker));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const save = async (ticker: string) => {
    setBusy(true);
    setError("");
    try {
      const r = await apiClient.patch<Item>(
        "/stocks/watchlist/" + encodeURIComponent(ticker),
        { notes: notes[ticker] },
      );
      setItems((prev) =>
        // Jawaban PATCH tidak memuat sinyal dan bursa: ambil catatannya saja.
        prev.map((i) =>
          i.stock_ticker === ticker ? { ...i, notes: r.data.notes } : i,
        ),
      );
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const currencyOf = (item: Item) =>
    quotes[item.stock_ticker]?.metadata.currency || item.currency || "";
  const exchangeOf = (item: Item) =>
    quotes[item.stock_ticker]?.metadata.exchange || item.exchange || "";
  const signalOf = (item: Item) => item.signal?.recommendation || NOT_ANALYSED;
  const sorted = items
    .filter((i) => !exchange || exchangeOf(i) === exchange)
    .filter((i) => !signal || signalOf(i) === signal)
    .sort((a, b) => {
      if (sort.startsWith("price")) {
        const currency = currencyOf(a).localeCompare(currencyOf(b));
        if (currency) return currency;
        const av = quotes[a.stock_ticker]?.current_price,
          bv = quotes[b.stock_ticker]?.current_price;
        if (av == null) return bv == null ? 0 : 1;
        if (bv == null) return -1;
        return sort === "price_asc" ? av - bv : bv - av;
      }
      if (sort.startsWith("change")) {
        const av = quotes[a.stock_ticker]?.change_percent,
          bv = quotes[b.stock_ticker]?.change_percent;
        if (av == null) return bv == null ? 0 : 1;
        if (bv == null) return -1;
        return sort === "change_asc" ? av - bv : bv - av;
      }
      return a.stock_ticker.localeCompare(b.stock_ticker);
    });
  return (
    <AppLayout>
      <div className="max-w-6xl mx-auto space-y-6">
        <header className="flex flex-wrap justify-between gap-4">
          <div>
            <h1 className="text-3xl font-bold">Watchlist Saham</h1>
            <p>Harga penutupan harian, sinyal AI terakhir, dan catatan pribadi.</p>
            {auto && <AutoAnalysisLine status={auto} />}
          </div>
          <div className="flex gap-2 self-start">
            <Button
              onClick={() => {
                setDialogError("");
                dialog.current?.showModal();
              }}
            >
              Tambah Saham
            </Button>
            <Button
              variant="outline"
              disabled={loading || busy}
              onClick={() => {
                setLoading(true);
                void load();
              }}
            >
              Muat Ulang
            </Button>
          </div>
        </header>
        <div className="grid grid-cols-2 gap-3 sm:flex sm:flex-wrap">
          <label className="text-sm text-slate-400">
            Filter bursa
            <select
              className={selectClass}
              value={exchange}
              onChange={(e) => setExchange(e.target.value)}
            >
              <option value="">Semua bursa</option>
              {[...new Set(items.map(exchangeOf).filter(Boolean))]
                .sort()
                .map((v) => (
                  <option key={v}>{v}</option>
                ))}
            </select>
          </label>
          <label className="text-sm text-slate-400">
            Filter sinyal AI
            <select
              className={selectClass}
              value={signal}
              onChange={(e) => setSignal(e.target.value)}
            >
              <option value="">Semua sinyal</option>
              {[...SIGNALS, NOT_ANALYSED].map((v) => (
                <option key={v} value={v}>
                  {v === NOT_ANALYSED ? "Belum dianalisis" : v} (
                  {items.filter((i) => signalOf(i) === v).length})
                </option>
              ))}
            </select>
          </label>
          <label className="col-span-2 text-sm text-slate-400">
            Urutkan
            <select
              className={selectClass}
              value={sort}
              onChange={(e) => setSort(e.target.value)}
            >
              <option value="name">Kode saham</option>
              <option value="change">Perubahan tertinggi</option>
              <option value="change_asc">Perubahan terendah</option>
              <option value="price_asc">Harga terendah per mata uang</option>
              <option value="price_desc">Harga tertinggi per mata uang</option>
            </select>
          </label>
        </div>
        {sort.startsWith("price") && (
          <p className="text-sm">
            Harga diurutkan dalam kelompok mata uang yang sama, tanpa konversi
            IDR/USD. Nilai kosong berada di akhir kelompok.
          </p>
        )}
        {loading && <p role="status">Memuat watchlist…</p>}
        {error && (
          <p role="alert" className="text-red-300">
            {error}
          </p>
        )}
        {!loading && !items.length && (
          <p>
            Watchlist masih kosong. Tambahkan saham dari pencarian atau halaman
            detail.
          </p>
        )}
        {!loading && !!items.length && !sorted.length && (
          <p>Tidak ada saham yang cocok dengan filter ini.</p>
        )}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {sorted.map((i) => (
            <Card key={i.id} variant="glass">
              <CardContent>
                <Link
                  className="text-xl font-semibold underline"
                  href={"/stock/" + encodeURIComponent(i.stock_ticker)}
                >
                  {i.stock_ticker}
                </Link>
                <p>{i.company_name}</p>
                <div className="mt-2">
                  <SignalLabel signal={i.signal} />
                </div>
                <p className="text-2xl mt-3">
                  {formatPrice(
                    quotes[i.stock_ticker]?.current_price,
                    quotes[i.stock_ticker]?.metadata.currency,
                  )}
                </p>
                <p>
                  Perubahan:{" "}
                  <span
                    className={changeTone(quotes[i.stock_ticker]?.change_percent)}
                  >
                    {formatPercent(quotes[i.stock_ticker]?.change_percent, 2, true)}
                  </span>
                </p>
                <DataStatus metadata={quotes[i.stock_ticker]?.metadata} />
                <label className="block mt-4" htmlFor={"notes-" + i.id}>
                  Catatan pribadi
                </label>
                <textarea
                  id={"notes-" + i.id}
                  className="w-full rounded bg-slate-900 border border-slate-700 p-2"
                  maxLength={500}
                  value={notes[i.stock_ticker] || ""}
                  onChange={(e) =>
                    setNotes((prev) => ({
                      ...prev,
                      [i.stock_ticker]: e.target.value,
                    }))
                  }
                />
                <div className="flex gap-2 mt-2">
                  <Button
                    variant="outline"
                    disabled={
                      busy || (notes[i.stock_ticker] || "") === (i.notes || "")
                    }
                    onClick={() => save(i.stock_ticker)}
                  >
                    Simpan Catatan
                  </Button>
                  <Button
                    variant="outline"
                    disabled={busy}
                    onClick={() => remove(i.stock_ticker)}
                  >
                    Hapus
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
        <dialog
          ref={dialog}
          aria-labelledby="watchlist-dialog-title"
          className="rounded-xl bg-slate-900 text-white p-6 border border-slate-600 w-[min(90vw,520px)] backdrop:bg-black/60"
        >
          <h2 id="watchlist-dialog-title" className="text-xl mb-4">
            Tambah Saham ke Watchlist
          </h2>
          <label htmlFor="watchlist-query">
            Cari kode atau nama perusahaan
          </label>
          <input
            id="watchlist-query"
            className="w-full p-3 rounded bg-slate-800 mt-2"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            autoComplete="off"
          />
          {dialogError && (
            <p role="alert" className="text-red-300">
              {dialogError}
            </p>
          )}
          <ul className="my-4 space-y-2">
            {results.map((s) => (
              <li key={s.ticker}>
                <button
                  disabled={
                    busy || items.some((i) => i.stock_ticker === s.ticker)
                  }
                  className="w-full text-left border border-slate-700 rounded p-3"
                  onClick={() => add(s)}
                >
                  {s.ticker} · {s.company_name}{" "}
                  {items.some((i) => i.stock_ticker === s.ticker)
                    ? "· Sudah ditambahkan"
                    : ""}
                  <span className="block text-xs text-slate-400">
                    {s.exchange || "Bursa belum diketahui"} ·{" "}
                    {s.currency || "Mata uang belum diketahui"}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {query.length >= 2 && !results.length && (
            <p>
              Belum ditemukan. Sinkronkan instrumen pada halaman detail terlebih
              dahulu.
            </p>
          )}
          <Button variant="outline" onClick={() => dialog.current?.close()}>
            Tutup
          </Button>
        </dialog>
      </div>
    </AppLayout>
  );
}
