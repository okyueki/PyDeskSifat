import { Link } from "react-router-dom";
import { m } from "motion/react";
import { ArrowRight, CheckCircle2, Clock, Sparkles } from "lucide-react";
import { prefetchRoute } from "../prefetch";
import type { ModuleItem } from "../types";

interface HomePageProps {
  modules: ModuleItem[];
  loading: boolean;
}

export function HomePage({ modules, loading }: HomePageProps) {
  return (
    <div className="space-y-6">
      <section className="rounded-2xl bg-primary text-white p-6 sm:p-8 shadow-sm">
        <div className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1 text-[11px] font-bold uppercase tracking-wider text-accent mb-3">
          <Sparkles className="h-3.5 w-3.5" />
          React + TypeScript · FastAPI
        </div>
        <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight">
          Pusat Analitik SIMRS
        </h1>
        <p className="mt-2 max-w-2xl text-sm text-[#D7EDE5]">
          Seluruh modul analitik berjalan di antarmuka React + TypeScript dengan
          engine backend Python (Polars, scikit-learn, dan ETL Khanza).
        </p>
      </section>

      {loading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[1, 2, 3].map((i) => (
            <div
              key={i}
              className="h-48 animate-pulse rounded-2xl border border-outline bg-white"
            />
          ))}
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {modules.map((mItem, idx) => {
            const target = mItem.react_path ?? `/${mItem.name}`;
            return (
            <m.div
              key={mItem.name}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.2, delay: idx * 0.03, ease: "easeOut" }}
              className="h-full"
            >
            <Link
              to={target}
              onMouseEnter={() => prefetchRoute(target)}
              onFocus={() => prefetchRoute(target)}
              className="block h-full"
            >
              <div className="group flex h-full flex-col justify-between rounded-2xl border border-outline bg-white p-5 transition hover:border-primary/40 hover:shadow-md">
                <div>
                  <div className="flex items-center justify-between gap-2 mb-3">
                    <span className="rounded-lg bg-surface-subtle px-2.5 py-1 text-[11px] font-bold font-mono text-primary">
                      {mItem.kode}
                    </span>
                    {mItem.siap ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[10.5px] font-semibold text-emerald-700">
                        <CheckCircle2 className="h-3 w-3" /> Siap
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-[10.5px] font-semibold text-amber-700">
                        <Clock className="h-3 w-3" /> Belum ETL
                      </span>
                    )}
                  </div>
                  <h2 className="text-base font-bold text-ink group-hover:text-primary transition">
                    {mItem.title}
                  </h2>
                  <p className="mt-1.5 text-xs leading-relaxed text-muted">
                    {mItem.ringkasan}
                  </p>
                </div>

                <div className="mt-4 flex items-center justify-between pt-3 border-t border-outline/70 text-xs font-semibold text-primary">
                  <span>Buka modul</span>
                  <ArrowRight className="h-4 w-4 transition group-hover:translate-x-0.5" />
                </div>
              </div>
            </Link>
            </m.div>
            );
          })}
        </div>
      )}
    </div>
  );
}
