"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { login as apiLogin, register } from "@/api/auth";
import styles from "../login/login.module.css"; // Reusing the same premium glass card styles
import { UserPlus } from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { Input } from "@/components/ui/Input";

export default function RegisterPage() {
  const router = useRouter();
  const { login: contextLogin } = useAuth();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");

    if (password.length < 8) {
      setError("Kata sandi minimal 8 karakter.");
      return;
    }
    setLoading(true);
    try {
      await register(fullName, email, password);
    } catch (err: unknown) {
      setError(
        err instanceof Error
          ? err.message
          : "Gagal melakukan registrasi. Silakan coba lagi.",
      );
      setLoading(false);
      return;
    }
    // Account exists now: sign in directly instead of asking for the same credentials again.
    try {
      const data = await apiLogin(email, password);
      await contextLogin(data.access_token, data.refresh_token);
      router.push("/dashboard?welcome=1");
    } catch {
      router.push("/login");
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
            <UserPlus size={40} color="var(--accent-primary)" />
          </div>
          <h1 className={styles.title}>Buat Akun</h1>
          <p className={styles.subtitle}>
            Gratis 3 analisis AI per hari. Tanpa kartu kredit.
          </p>
        </div>

        {error && (
          <div className={styles.error} role="alert">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className={styles.form}>
          <div className={styles.inputGroup}>
            <Input
              label="Nama lengkap"
              id="fullName"
              type="text"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Nama Anda"
              autoComplete="name"
              minLength={2}
              required
            />
          </div>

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
              placeholder="Minimal 8 karakter"
              autoComplete="new-password"
              minLength={8}
              required
            />
          </div>

          <p className="text-xs text-slate-400">
            AI Stock Analyzer adalah alat bantu analisis teknikal, bukan nasihat
            investasi. Keputusan dan risiko transaksi sepenuhnya milik Anda.
          </p>

          <button type="submit" className={styles.button} disabled={loading}>
            {loading ? "Membuat akun..." : "Daftar"}
          </button>
        </form>

        <div className={styles.footer}>
          Sudah punya akun?{" "}
          <Link href="/login" className={styles.link}>
            Masuk di sini
          </Link>
        </div>
      </div>
    </div>
  );
}
