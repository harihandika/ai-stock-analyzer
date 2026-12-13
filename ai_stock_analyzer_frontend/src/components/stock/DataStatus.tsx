import { MarketMetadata } from "@/services/market";

const STATE_LABEL: Record<MarketMetadata["data_state"], [string, string]> = {
  fresh: ["Terbaru", "bg-emerald-500/15 text-emerald-300"],
  stale: ["Data lama", "bg-amber-500/15 text-amber-300"],
  demo: ["DATA DEMO", "bg-rose-500/20 text-rose-200"],
  unknown: ["Keterkinian belum diverifikasi", "bg-slate-500/20 text-slate-300"],
  unavailable: ["Belum tersedia", "bg-slate-500/20 text-slate-300"],
};

function formatDate(value: string | null) {
  if (!value) return "tanggal belum diketahui";
  const date = new Date(value + (value.length === 10 ? "T00:00:00" : ""));
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleDateString("id-ID", {
        day: "numeric",
        month: "short",
        year: "numeric",
      });
}

/** One readable line plus an expandable block for provenance details. */
export function DataStatus({ metadata }: { metadata?: MarketMetadata | null }) {
  if (!metadata || metadata.data_state === "unavailable")
    return <p className="text-sm text-slate-400">Data pasar belum tersedia.</p>;
  const [label, tone] = STATE_LABEL[metadata.data_state] || STATE_LABEL.unknown;
  return (
    <div className="text-xs text-slate-400 space-y-1">
      <p className="flex flex-wrap items-center gap-2">
        <span>
          Penutupan {formatDate(metadata.market_as_of)} ·{" "}
          {metadata.source || "sumber belum diketahui"}
          {metadata.exchange ? " · " + metadata.exchange : ""}
        </span>
        <span className={"rounded-full px-2 py-0.5 " + tone}>{label}</span>
      </p>
      <details>
        <summary className="cursor-pointer select-none">Detail data</summary>
        <div className="mt-1 space-y-1">
          {metadata.data_state === "unknown" && (
            <p>
              Tanggal sesi belum dicocokkan dengan kalender bursa, jadi
              aplikasi tidak menyatakan data ini sebagai yang terbaru.
            </p>
          )}
          {metadata.price_adjustment === "split_and_dividend_adjusted" && (
            <p>Harga historis disesuaikan untuk split dan dividen.</p>
          )}
          {metadata.fetched_at && (
            <p>
              Diambil:{" "}
              {new Date(metadata.fetched_at).toLocaleString("id-ID", {
                timeZone: "Asia/Jakarta",
              })}{" "}
              WIB
            </p>
          )}
          <p>
            Zona sesi: {metadata.session_timezone || "belum diketahui"} · Status
            pasar:{" "}
            {metadata.market_status === "open"
              ? "buka"
              : metadata.market_status === "closed"
                ? "tutup"
                : "belum diverifikasi"}
          </p>
          {metadata.volume_adjustment &&
            metadata.volume_adjustment !== "unknown" && (
              <p>
                Volume:{" "}
                {metadata.volume_adjustment === "split_adjusted"
                  ? "disesuaikan split oleh provider"
                  : "sesuai laporan provider"}
              </p>
            )}
        </div>
      </details>
    </div>
  );
}
