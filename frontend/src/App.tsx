import { Suspense, useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { LazyMotion, domMax } from "motion/react";
import { apiFetch } from "./api";
import { Layout } from "./components/Layout";
import { HomePage } from "./pages/HomePage";
import { LoginPage } from "./pages/LoginPage";
import { lazyPage } from "./prefetch";
import type { ModuleItem } from "./types";

const DiabetesPage = lazyPage("/diabetes", "DiabetesPage");
const IntegrasiPage = lazyPage("/integrasi", "IntegrasiPage");
const KeuanganPage = lazyPage("/keuangan", "KeuanganPage");
const SdmPage = lazyPage("/sdm", "SdmPage");
const RujukanPage = lazyPage("/rujukan", "RujukanPage");
const PemantauanPage = lazyPage("/pemantauan", "PemantauanPage");
const FarmasiPage = lazyPage("/farmasi", "FarmasiPage");

function PageFallback() {
  return (
    <div className="space-y-4">
      <div className="h-24 rounded-2xl border border-outline shimmer" />
      <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
        <div className="h-20 rounded-2xl border border-outline shimmer" />
        <div className="h-20 rounded-2xl border border-outline shimmer" />
        <div className="h-20 rounded-2xl border border-outline shimmer" />
        <div className="h-20 rounded-2xl border border-outline shimmer" />
      </div>
      <div className="h-64 rounded-2xl border border-outline shimmer" />
    </div>
  );
}

export function App() {
  const [user, setUser] = useState<string | null>(null);
  const [checked, setChecked] = useState(false);
  const [modules, setModules] = useState<ModuleItem[]>([]);

  useEffect(() => {
    apiFetch<{ user: string | null; modules?: ModuleItem[] }>("/api/me")
      .then((res) => {
        setUser(res.user);
        setModules(res.modules ?? []);
      })
      .catch(() => {
        setUser(null);
        setModules([]);
      })
      .finally(() => setChecked(true));
  }, []);

  const handleLogin = (loggedUser: string) => {
    setUser(loggedUser);
    apiFetch<{ modules: ModuleItem[] }>("/api/modules")
      .then((res) => setModules(res.modules))
      .catch(() => {});
  };

  if (!checked) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-surface text-sm text-muted">
        Memuat SIMRS Analytics...
      </div>
    );
  }

  return (
    <LazyMotion features={domMax} strict>
    <BrowserRouter>
      <Routes>
        <Route
          path="/login"
          element={
            user ? <Navigate to="/" replace /> : <LoginPage onLogin={handleLogin} />
          }
        />
        <Route
          path="/*"
          element={
            user ? (
              <Layout
                user={user}
                modules={modules}
                onLogout={() => {
                  setUser(null);
                  setModules([]);
                }}
              >
                <Suspense fallback={<PageFallback />}>
                  <Routes>
                    <Route
                      path="/"
                      element={<HomePage modules={modules} loading={false} />}
                    />
                    <Route path="/diabetes" element={<DiabetesPage />} />
                    <Route path="/integrasi" element={<IntegrasiPage />} />
                    <Route path="/keuangan" element={<KeuanganPage />} />
                    <Route path="/sdm" element={<SdmPage />} />
                    <Route path="/rujukan" element={<RujukanPage />} />
                    <Route path="/pemantauan" element={<PemantauanPage />} />
                    <Route path="/farmasi" element={<FarmasiPage />} />
                    <Route path="*" element={<Navigate to="/" replace />} />
                  </Routes>
                </Suspense>
              </Layout>
            ) : (
              <Navigate to="/login" replace />
            )
          }
        />
      </Routes>
    </BrowserRouter>
    </LazyMotion>
  );
}
