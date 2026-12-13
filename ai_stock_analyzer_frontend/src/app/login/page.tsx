"use client";

import { useState, useSyncExternalStore } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { login as apiLogin } from "@/api/auth";
import styles from "./login.module.css";
import { LogIn } from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { Input } from "@/components/ui/Input";
import { safeNextPath } from "@/services/navigation";

const noop = () => () => {};
const emptyNotice = () => "";
function noticeFromUrl() {
  const params = new URLSearchParams(window.location.search);
  if (params.get("deleted"))
    return "Akun Anda dan seluruh data pribadinya telah dihapus.";
  if (params.get("next")) return "Silakan masuk untuk melanjutkan.";
  return "";
}

export default function LoginPage() {
  const router = useRouter();
  const { login: contextLogin } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  // Read once from the URL on the client; the prerendered HTML has no notice.
  const notice = useSyncExternalStore(noop, noticeFromUrl, emptyNotice);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);

    try {
      const data = await apiLogin(email, password);
      // Sinkronkan state AuthContext
      await contextLogin(data.access_token, data.refresh_token);

      router.push(safeNextPath());
    } catch (err: unknown) {
      setError(
        err instanceof Error
          ? err.message
          : "Gagal melakukan login. Silakan coba lagi.",
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className={styles.container}>
      <div className={`${styles.loginCard} glass-panel`}>
        <div className={styles.header}>
          <div
            style={{
              display: "flex",
              justifyContent: "center",
              marginBottom: "1rem",
            }}
          >
            <LogIn size={40} color="var(--accent-primary)" />
          </div>
          <h1 className={styles.title}>Selamat Datang Kembali</h1>
          <p className={styles.subtitle}>Masuk ke AI Stock Analyzer</p>
        </div>

        {notice && !error && (
          <p role="status" className="text-sm text-center text-slate-300 mb-4">
            {notice}
          </p>
        )}
        {error && (
          <div className={styles.error} role="alert">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className={styles.form}>
          <div className={styles.inputGroup}>
            <Input
              label="Email"
              id="email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="nama@email.com"
              autoComplete="email"
              required
            />
          </div>

          <div className={styles.inputGroup}>
            <Input
              label="Kata sandi"
              id="password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              autoComplete="current-password"
              required
            />
          </div>

          <button type="submit" className={styles.button} disabled={loading}>
            {loading ? "Memproses..." : "Masuk"}
          </button>
        </form>

        <div className={styles.footer}>
          <p>
            <Link className="inline-block p-2 underline" href="/reset-password">
              Lupa kata sandi?
            </Link>
          </p>
          Belum punya akun?{" "}
          <Link href="/register" className={styles.link}>
            Daftar gratis
          </Link>
        </div>
      </div>
    </div>
  );
}
