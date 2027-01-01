import { type ReactNode, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { m } from "motion/react";
import {
  Activity,
  Home,
  LogOut,
  Menu,
  X,
} from "lucide-react";
import { apiFetch } from "../api";
import { prefetchRoute } from "../prefetch";
import type { ModuleItem } from "../types";

interface LayoutProps {
  user: string;
  modules: ModuleItem[];
  onLogout: () => void;
  children: ReactNode;
}

export function Layout({ user, modules, onLogout, children }: LayoutProps) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await apiFetch("/api/logout", { method: "POST" }).catch(() => {});
    onLogout();
    navigate("/login");
  };

  const sidebarContent = (
    <div className="flex h-full flex-col bg-primary text-white">
      <div className="flex items-center justify-between px-4 py-5 border-b border-white/10">
        <Link to="/" className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-accent text-primary font-extrabold text-sm">
            SA
          </div>
          <div>
            <div className="text-sm font-bold leading-tight tracking-tight">
              SIMRS Analytics
            </div>
            <div className="text-[10.5px] font-medium text-[#B8DDD0]">
              React + FastAPI
            </div>
          </div>
        </Link>
        <button
          onClick={() => setMobileOpen(false)}
          className="lg:hidden rounded-lg p-1 text-white/70 hover:bg-white/10"
          aria-label="Tutup menu"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-1">
        <Link
          to="/"
          onClick={() => setMobileOpen(false)}
          className={`flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm font-medium transition ${
            location.pathname === "/"
              ? "bg-white/15 text-white"
              : "text-[#D7EDE5] hover:bg-white/10"
          }`}
        >
          <Home className="h-4 w-4 shrink-0" />
          Beranda
        </Link>

        <div className="pt-4 pb-1 px-3 text-[10.5px] font-bold uppercase tracking-wider text-[#9BCBBC]">
          Modul Analitik
        </div>
        {modules.map((m) => {
          const target = m.react_path ?? `/${m.name}`;
          const active = location.pathname === target;
          return (
            <Link
              key={m.name}
              to={target}
              onMouseEnter={() => prefetchRoute(target)}
              onFocus={() => prefetchRoute(target)}
              onClick={() => setMobileOpen(false)}
              className={`flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm font-medium transition ${
                active
                  ? "bg-accent text-primary font-semibold"
                  : "text-[#D7EDE5] hover:bg-white/10"
              }`}
            >
              <Activity className="h-4 w-4 shrink-0" />
              <span className="truncate">{m.title}</span>
            </Link>
          );
        })}
      </nav>

      <div className="border-t border-white/10 p-3">
        <div className="flex items-center justify-between rounded-xl bg-white/10 px-3 py-2">
          <div className="min-w-0">
            <div className="text-[11px] text-[#B8DDD0]">Masuk sebagai</div>
            <div className="truncate text-xs font-semibold font-mono">{user}</div>
          </div>
          <button
            onClick={handleLogout}
            className="rounded-lg p-1.5 text-[#D7EDE5] hover:bg-white/15 transition"
            title="Keluar"
            aria-label="Keluar"
          >
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex bg-surface">
      <aside className="hidden lg:block w-60 shrink-0 sticky top-0 h-screen">
        {sidebarContent}
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/40"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-10 w-64 max-w-[85vw] h-full shadow-xl">
            {sidebarContent}
          </aside>
        </div>
      )}

      <div className="flex-1 min-w-0 flex flex-col">
        <header className="lg:hidden sticky top-0 z-30 flex items-center justify-between bg-primary text-white px-4 py-3 shadow-sm">
          <button
            onClick={() => setMobileOpen(true)}
            className="rounded-lg p-1.5 hover:bg-white/10"
            aria-label="Buka menu"
          >
            <Menu className="h-5 w-5" />
          </button>
          <span className="text-sm font-bold">SIMRS Analytics</span>
          <span className="w-8" />
        </header>

        <m.main
          key={location.pathname}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.18, ease: "easeOut" }}
          className="flex-1 p-4 sm:p-6 lg:p-8 max-w-[1440px] w-full mx-auto"
        >
          {children}
        </m.main>
      </div>
    </div>
  );
}
