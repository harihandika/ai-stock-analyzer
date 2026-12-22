"use client";

import { useState, useEffect } from "react";
import { AppLayout } from "@/components/layout/AppLayout";
import { apiClient, getUserQuota, errorMessage } from "@/services/api";
import { AccountForms } from "@/components/AccountForms";
import { useAuth } from "@/contexts/AuthContext";

interface UserData {
  id: string;
  email: string;
  full_name: string;
  subscription_tier: string;
  analysis_quota_used: number;
  quota_used: number;
  quota_reserved: number;
  quota_remaining: number | null;
  quota_limit: number | null;
  quota_reset_at: string;
  created_at: string;
  notifications_enabled: boolean;
  auto_analysis_limit: number;
}

export default function SettingsPage() {
  const { logout: signOut } = useAuth();
  const [user, setUser] = useState<UserData | null>(null);
  // Dianggap sudah diisi sampai server menjawab, supaya tidak ada peringatan keliru.
  const [aiConfigured, setAiConfigured] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const fetchUserData = async () => {
      try {
        const response = await getUserQuota();
        setUser(response.data);
      } catch (err: unknown) {
        setError(errorMessage(err));
      } finally {
        setLoading(false);
      }
    };
    fetchUserData();
    apiClient
      .get<{ ai_configured: boolean }>("/analysis/health")
      .then((r) => setAiConfigured(r.data.ai_configured))
      .catch(() => undefined);
  }, []);

  const handleLogout = () => signOut();

  const unlimited = user?.quota_limit == null;
  const exhausted = !unlimited && (user?.quota_remaining ?? 0) <= 0;

  return (
    <AppLayout>
      <div className="max-w-4xl mx-auto py-8">
        <h1 className="text-3xl font-bold mb-8">Pengaturan akun</h1>

        {loading ? (
          <div className="flex justify-center py-20">
            <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary-500"></div>
          </div>
        ) : error ? (
          <div className="bg-red-500/10 border border-red-500/50 text-red-500 p-4 rounded-lg mb-6">
            {error}
          </div>
        ) : user ? (
          <div className="space-y-6">
            {/* Profile Card */}
            <div className="bg-dark-800/50 backdrop-blur-md border border-dark-600 rounded-xl p-6">
              <h2 className="text-xl font-semibold mb-4">Informasi profil</h2>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                <div>
                  <p className="text-sm text-gray-400">Nama lengkap</p>
                  <p className="text-lg font-medium">{user.full_name}</p>
                </div>
                <div>
                  <p className="text-sm text-gray-400">Alamat email</p>
                  <p className="text-lg font-medium">{user.email}</p>
                </div>
                <div>
                  <p className="text-sm text-gray-400">Paket akun</p>
                  <span
                    className={`inline-block mt-1 px-3 py-1 rounded-full text-xs font-semibold ${
                      user.subscription_tier === "premium"
                        ? "bg-yellow-500/20 text-yellow-500 border border-yellow-500/50"
                        : "bg-gray-700 text-gray-300"
                    }`}
                  >
                    {user.subscription_tier === "premium" ? "Premium" : "Gratis"}
                  </span>
                </div>
                <div>
                  <p className="text-sm text-gray-400">Bergabung sejak</p>
                  <p className="text-lg font-medium">
                    {new Date(user.created_at).toLocaleDateString("id-ID", {
                      year: "numeric",
                      month: "long",
                      day: "numeric",
                    })}
                  </p>
                </div>
              </div>
            </div>

            {/* Quota Card */}
            <div className="bg-dark-800/50 backdrop-blur-md border border-dark-600 rounded-xl p-6">
              <h2 className="text-xl font-semibold mb-4">Kuota analisis AI</h2>
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-gray-400 mb-2">Pemakaian hari ini</p>
                  <p className="text-3xl font-bold">
                    <span
                      className={
                        exhausted ? "text-red-500" : "text-primary-500"
                      }
                    >
                      {user.quota_used}
                    </span>
                    <span className="text-gray-500 text-xl font-normal">
                      {" "}
                      / {unlimited ? "Tidak terbatas" : user.quota_limit}
                    </span>
                  </p>
                </div>
                {!unlimited && (
                  <div className="w-1/2">
                    <div className="h-4 w-full bg-dark-700 rounded-full overflow-hidden">
                      <div
                        className={`h-full ${exhausted ? "bg-red-500" : "bg-primary-500"}`}
                        style={{
                          width: `${Math.min((user.quota_used / Number(user.quota_limit)) * 100, 100)}%`,
                        }}
                      ></div>
                    </div>
                  </div>
                )}
              </div>
            </div>

            <p className="text-sm text-slate-400">
              Sisa kuota: {user.quota_remaining ?? "Tidak terbatas"} · Sedang
              diproses: {user.quota_reserved}. Reset berikutnya:{" "}
              {new Date(user.quota_reset_at).toLocaleString("id-ID", {
                timeZone: "Asia/Jakarta",
              })}{" "}
              WIB.
            </p>
            <AccountForms
              name={user.full_name}
              notificationsEnabled={user.notifications_enabled}
              autoAnalysisLimit={user.auto_analysis_limit}
              aiConfigured={aiConfigured}
              quotaLimit={user.quota_limit}
              onSaved={async () => {
                const r = await getUserQuota();
                setUser(r.data);
              }}
            />
            {/* Actions */}
            <div className="flex justify-end pt-4">
              <button
                onClick={handleLogout}
                className="bg-red-500/20 hover:bg-red-500/30 text-red-500 border border-red-500/50 px-6 py-2 rounded-lg font-medium transition-colors"
              >
                Keluar
              </button>
            </div>
          </div>
        ) : null}
      </div>
    </AppLayout>
  );
}
