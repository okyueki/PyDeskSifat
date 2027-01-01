import { type ReactNode, useId } from "react";
import { m } from "motion/react";
import { Download } from "lucide-react";

export const formatRp = (n: number | null | undefined) =>
  new Intl.NumberFormat("id-ID", {
    style: "currency",
    currency: "IDR",
    maximumFractionDigits: 0,
  }).format(Number(n ?? 0));

export const formatNum = (n: number | null | undefined) =>
  new Intl.NumberFormat("id-ID").format(Number(n ?? 0));

export function fmtLocalDate(d: Date) {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function defaultRange(days: number) {
  const sampai = new Date();
  const dari = new Date();
  dari.setDate(sampai.getDate() - days);
  return { dari: fmtLocalDate(dari), sampai: fmtLocalDate(sampai) };
}

export function PageHeader({
  eyebrow,
  title,
  subtitle,
  csvUrl,
  actions,
}: {
  eyebrow?: string;
  title: string;
  subtitle?: string;
  csvUrl?: string;
  actions?: ReactNode;
}) {
  return (
    <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between rounded-2xl border border-outline bg-white p-5 sm:p-6">
      <div>
        {eyebrow && (
          <div className="text-[11px] font-bold uppercase tracking-wider text-primary mb-1">
            {eyebrow}
          </div>
        )}
        <h1 className="text-2xl font-extrabold tracking-tight text-ink">
          {title}
        </h1>
        {subtitle && <p className="mt-1 text-xs text-muted">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {csvUrl && (
          <a
            href={csvUrl}
            className="inline-flex items-center gap-1.5 rounded-xl border border-outline bg-white px-3.5 py-2 text-xs font-semibold text-ink hover:bg-surface-subtle transition"
          >
            <Download className="h-3.5 w-3.5" />
            Unduh CSV
          </a>
        )}
        {actions}
      </div>
    </section>
  );
}

export function TabBar<T extends string>({
  tabs,
  active,
  onChange,
}: {
  tabs: Array<{ key: T; label: string }>;
  active: T;
  onChange: (key: T) => void;
}) {
  const groupId = useId();
  return (
    <div className="flex flex-wrap gap-2">
      {tabs.map((t) => {
        const isActive = active === t.key;
        return (
          <button
            key={t.key}
            onClick={() => onChange(t.key)}
            className={`relative rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
              isActive
                ? "text-white"
                : "border border-outline bg-white text-muted hover:text-ink hover:bg-surface-subtle"
            }`}
          >
            {isActive && (
              <m.span
                layoutId={`tab-pill-${groupId}`}
                transition={{ type: "spring", stiffness: 500, damping: 38 }}
                className="absolute inset-0 rounded-xl bg-primary shadow-sm"
              />
            )}
            <span className="relative z-10">{t.label}</span>
          </button>
        );
      })}
    </div>
  );
}

export function KpiCard({
  label,
  value,
  sub,
  tone = "default",
  loading = false,
}: {
  label: string;
  value: string | number;
  sub?: string;
  tone?: "default" | "danger" | "warn" | "info" | "ok";
  loading?: boolean;
}) {
  const toneClass =
    tone === "danger"
      ? "text-red-700"
      : tone === "warn"
      ? "text-amber-700"
      : tone === "info"
      ? "text-sky-700"
      : tone === "ok"
      ? "text-emerald-700"
      : "text-ink";
  return (
    <m.div
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.18, ease: "easeOut" }}
      className="rounded-2xl border border-outline bg-white p-4"
    >
      <div className="text-[11px] font-bold uppercase tracking-wide text-muted">
        {label}
      </div>
      {loading ? (
        <>
          <div className="mt-2 h-7 w-2/3 rounded-lg shimmer" />
          <div className="mt-1.5 h-3 w-1/2 rounded shimmer" />
        </>
      ) : (
        <>
          <div className={`mt-1 text-xl font-extrabold font-mono ${toneClass}`}>
            {value}
          </div>
          {sub && <div className="mt-0.5 text-[11px] text-muted">{sub}</div>}
        </>
      )}
    </m.div>
  );
}

export function DateFilterBar({
  dari,
  sampai,
  onDari,
  onSampai,
  extra,
}: {
  dari: string;
  sampai: string;
  onDari: (v: string) => void;
  onSampai: (v: string) => void;
  extra?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end gap-3 rounded-2xl border border-outline bg-white p-4">
      <label className="block">
        <span className="mb-1 block text-[10.5px] font-bold uppercase text-muted">
          Dari
        </span>
        <input
          type="date"
          value={dari}
          onChange={(e) => onDari(e.target.value)}
          className="rounded-lg border border-outline px-2.5 py-1.5 text-xs font-mono"
        />
      </label>
      <label className="block">
        <span className="mb-1 block text-[10.5px] font-bold uppercase text-muted">
          Sampai
        </span>
        <input
          type="date"
          value={sampai}
          onChange={(e) => onSampai(e.target.value)}
          className="rounded-lg border border-outline px-2.5 py-1.5 text-xs font-mono"
        />
      </label>
      {extra}
    </div>
  );
}

export function DataTable<T extends Record<string, unknown>>({
  title,
  columns,
  rows,
  emptyText = "Belum ada data untuk filter saat ini.",
  loading = false,
}: {
  title?: string;
  columns: Array<{
    key: string;
    label: string;
    mono?: boolean;
    align?: "left" | "right";
    render?: (row: T) => ReactNode;
  }>;
  rows: T[];
  emptyText?: string;
  loading?: boolean;
}) {
  const showSkeletonRows = loading && rows.length === 0;
  return (
    <div className="rounded-2xl border border-outline bg-white overflow-hidden">
      {title && (
        <div className="flex items-center justify-between px-4 py-3 border-b border-outline">
          <span className="text-xs font-bold text-ink">
            {showSkeletonRows ? title : `${title} (${rows.length})`}
          </span>
          {loading && (
            <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-primary">
              <span className="h-1.5 w-1.5 rounded-full bg-primary animate-pulse" />
              Memuat data...
            </span>
          )}
        </div>
      )}
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="bg-surface-subtle text-[11px] font-bold uppercase text-muted">
            <tr>
              {columns.map((c) => (
                <th
                  key={c.key}
                  className={`px-3.5 py-2.5 whitespace-nowrap ${
                    c.align === "right" ? "text-right" : ""
                  }`}
                >
                  {c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-outline/60">
            {showSkeletonRows ? (
              [0, 1, 2, 3, 4].map((rowIdx) => (
                <tr key={rowIdx}>
                  {columns.map((c) => (
                    <td key={c.key} className="px-3.5 py-3">
                      <div className="h-3.5 w-4/5 rounded shimmer" />
                    </td>
                  ))}
                </tr>
              ))
            ) : rows.length === 0 ? (
              <tr>
                <td
                  colSpan={columns.length}
                  className="px-4 py-8 text-center text-muted"
                >
                  {emptyText}
                </td>
              </tr>
            ) : (
              rows.map((r, i) => (
                <tr key={i} className="hover:bg-surface/60">
                  {columns.map((c) => (
                    <td
                      key={c.key}
                      className={`px-3.5 py-2.5 ${
                        c.mono ? "font-mono text-[11px]" : ""
                      } ${c.align === "right" ? "text-right" : ""}`}
                    >
                      {c.render
                        ? c.render(r)
                        : String(r[c.key] ?? "-")}
                    </td>
                  ))}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
