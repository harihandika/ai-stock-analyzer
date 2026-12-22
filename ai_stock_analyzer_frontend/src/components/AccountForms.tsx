"use client";
import { FormEvent, useState } from "react";
import Link from "next/link";
import { apiClient, errorMessage } from "@/services/api";
import { clearSession } from "@/services/session";
import { Input } from "@/components/ui/Input";

/** Pilihan yang diterima API; 0 berarti mati. */
const AUTO_LIMITS = [0, 3, 5, 10, 20];

export function AccountForms({
  name,
  notificationsEnabled,
  autoAnalysisLimit,
  aiConfigured,
  quotaLimit,
  onSaved,
}: {
  name: string;
  notificationsEnabled: boolean;
  autoAnalysisLimit: number;
  aiConfigured: boolean;
  quotaLimit: number | null;
  onSaved: () => Promise<void>;
}) {
  const [fullName, setFullName] = useState(name);
  const [notifications, setNotifications] = useState(notificationsEnabled);
  const [autoLimit, setAutoLimit] = useState(autoAnalysisLimit);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const save = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await apiClient.patch("/auth/me", {
        full_name: fullName,
        notifications_enabled: notifications,
        auto_analysis_limit: autoLimit,
      });
      await onSaved();
      setMessage("Profil dan preferensi disimpan.");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const change = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setError("");
    try {
      await apiClient.post("/auth/change-password", {
        current_password: f.get("current_password"),
        new_password: f.get("new_password"),
      });
      clearSession();
      window.location.assign("/login");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="space-y-6">
      <h2 className="text-xl">Profil dan preferensi</h2>
      <form onSubmit={save} className="space-y-4">
        <Input
          label="Nama lengkap"
          value={fullName}
          minLength={2}
          maxLength={255}
          required
          onChange={(e) => setFullName(e.target.value)}
        />
        <label className="flex gap-3 items-center">
          <input
            type="checkbox"
            checked={notifications}
            onChange={(e) => setNotifications(e.target.checked)}
          />
          Aktifkan notifikasi alert di aplikasi
        </label>
        <p className="text-sm">
          Jika dimatikan, semua alert dijeda tanpa menghapus riwayatnya.
        </p>
        <label className="block">
          Analisis AI otomatis untuk Watchlist
          <select
            className="mt-1 block min-h-11 w-full max-w-sm rounded bg-slate-900 p-2 text-base"
            value={autoLimit}
            onChange={(e) => setAutoLimit(Number(e.target.value))}
          >
            {AUTO_LIMITS.map((n) => (
              <option key={n} value={n}>
                {n ? `Maksimal ${n} saham per hari` : "Mati"}
              </option>
            ))}
          </select>
        </label>
        {autoLimit > 0 && !aiConfigured && (
          <p className="text-sm text-amber-300">
            Kunci API AI belum diisi di file .env server, jadi analisis otomatis
            belum akan berjalan.
          </p>
        )}
        {autoLimit > 0 && quotaLimit !== null && (
          <p className="text-sm text-amber-300">
            Akun Gratis dibatasi {quotaLimit} analisis per hari, termasuk yang
            manual. Analisis otomatis berhenti saat kuota habis.
          </p>
        )}
        <p className="text-sm">
          Setelah harga penutupan hari itu masuk, worker menganalisis saham di
          Watchlist satu per satu, dimulai dari yang sinyalnya paling lama. Setiap
          analisis memakai kuota akun dan jatah provider AI Anda. Hasil dan
          kegagalannya tercatat di{" "}
          <Link className="underline" href="/research?tab=monitoring">
            daftar job analisis
          </Link>
          .
        </p>
        <button className="border rounded p-3" disabled={busy}>
          Simpan profil
        </button>
      </form>
      <h2 className="text-xl">Ubah kata sandi</h2>
      <p>
        Setelah berhasil, Anda keluar dari semua perangkat dan perlu masuk kembali.
      </p>
      <form onSubmit={change} className="space-y-4">
        <Input
          name="current_password"
          label="Kata sandi saat ini"
          type="password"
          autoComplete="current-password"
          required
          maxLength={72}
        />
        <Input
          name="new_password"
          label="Kata sandi baru"
          type="password"
          autoComplete="new-password"
          required
          minLength={8}
          maxLength={72}
        />
        <button className="border rounded p-3" disabled={busy}>
          Ubah kata sandi dan keluar dari semua perangkat
        </button>
      </form>
      <DeleteAccount />
      {busy && <p role="status">Memproses…</p>}
      {message && <p role="status">{message}</p>}
      {error && (
        <p role="alert" className="text-red-300">
          {error}
        </p>
      )}
    </section>
  );
}

function DeleteAccount() {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const remove = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setError("");
    try {
      await apiClient.delete("/auth/me", {
        data: {
          password: f.get("delete_password"),
          confirmation: String(f.get("delete_confirmation") || "").trim(),
        },
      });
      clearSession();
      window.location.assign("/login?deleted=1");
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  };
  return (
    <section
      aria-labelledby="delete-account-heading"
      className="border border-red-500/40 rounded-xl p-6 space-y-4"
    >
      <h2 id="delete-account-heading" className="text-xl text-red-300">
        Hapus akun
      </h2>
      <p className="text-sm text-slate-300">
        Menghapus akun, watchlist, catatan, alert, rencana transaksi, filter,
        riwayat backtest, dan sesi Anda secara permanen. Tindakan ini tidak
        dapat dibatalkan.
      </p>
      {!open ? (
        <button
          type="button"
          className="border border-red-500/60 text-red-300 rounded p-3"
          onClick={() => setOpen(true)}
        >
          Saya ingin menghapus akun
        </button>
      ) : (
        <form onSubmit={remove} className="space-y-4">
          <Input
            name="delete_password"
            label="Kata sandi untuk konfirmasi"
            type="password"
            autoComplete="current-password"
            required
            maxLength={72}
          />
          <Input
            name="delete_confirmation"
            label='Ketik HAPUS untuk melanjutkan'
            required
            pattern="HAPUS"
            autoComplete="off"
          />
          <div className="flex gap-3">
            <button
              className="bg-red-600 hover:bg-red-500 text-white rounded p-3"
              disabled={busy}
            >
              {busy ? "Menghapus…" : "Hapus akun permanen"}
            </button>
            <button
              type="button"
              className="border rounded p-3"
              onClick={() => setOpen(false)}
              disabled={busy}
            >
              Batal
            </button>
          </div>
          {error && (
            <p role="alert" className="text-red-300">
              {error}
            </p>
          )}
        </form>
      )}
    </section>
  );
}
