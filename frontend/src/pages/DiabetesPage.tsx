import { useEffect, useMemo, useState } from "react";
import {
  Download,
  FileText,
  Search,
} from "lucide-react";
import { apiCachePeek, apiFetch } from "../api";
import { EChart } from "../components/EChart";
import { KpiCard, TabBar, defaultRange, formatRp } from "../components/Ui";
import type { DiabetesResponse } from "../types";

type TabKey = "triage" | "analitik" | "ml" | "config";

const FLAG_STYLE: Record<string, string> = {
  hipoglikemia: "bg-red-50 text-red-700 border-red-200",
  hiperglikemia: "bg-amber-50 text-amber-800 border-amber-200",
  belum_hba1c: "bg-sky-50 text-sky-700 border-sky-200",
  metformin_ginjal: "bg-red-50 text-red-700 border-red-200",
  steroid: "bg-purple-50 text-purple-700 border-purple-200",
  kehamilan: "bg-pink-50 text-pink-700 border-pink-200",
};

export function DiabetesPage() {
  const init = useMemo(() => defaultRange(90), []);
  const [tab, setTab] = useState<TabKey>("triage");
  const [dari, setDari] = useState(init.dari);
  const [sampai, setSampai] = useState(init.sampai);
  const [status, setStatus] = useState<"semua" | "aktif" | "pulang">("semua");
  const [bangsal, setBangsal] = useState("");
  const [flag, setFlag] = useState("");
  const [cari, setCari] = useState("");
  const [data, setData] = useState<DiabetesResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    const qs = new URLSearchParams({
      tab,
      dari,
      sampai,
      status,
      bangsal,
      flag,
    });
    const url = `/api/diabetes?${qs.toString()}`;
    const cached = apiCachePeek<DiabetesResponse>(url);
    if (cached) {
      setData(cached);
    }
    setLoading(!cached);
    setError("");
    apiFetch<DiabetesResponse>(url, {
      signal: controller.signal,
    })
      .then((res) => setData(res))
      .catch((err: unknown) => {
        if ((err as { name?: string })?.name !== "AbortError") {
          setError(err instanceof Error ? err.message : "Gagal memuat data.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [tab, dari, sampai, status, bangsal, flag]);

  const rowsTampil = useMemo(() => {
    const list = data?.aktif_rows ?? [];
    const q = cari.trim().toLowerCase();
    if (!q) return list;
    return list.filter(
      (r) =>
        r.nm_tampil.toLowerCase().includes(q) ||
        r.no_rkm_medis.toLowerCase().includes(q) ||
        r.no_rawat.toLowerCase().includes(q) ||
        r.nm_bangsal.toLowerCase().includes(q) ||
        r.nm_dokter.toLowerCase().includes(q) ||
        r.icd_dm.toLowerCase().includes(q)
    );
  }, [data?.aktif_rows, cari]);

  const bangsalOption = useMemo(() => {
    const rows = (data?.bangsal_rows ?? []).slice(0, 12);
    return {
      tooltip: { trigger: "axis" },
      legend: { bottom: 0, textStyle: { fontSize: 11 } },
      grid: { left: 10, right: 16, top: 18, bottom: 38, containLabel: true },
      xAxis: {
        type: "category",
        data: rows.map((r) => r.nm_bangsal),
        axisLabel: { fontSize: 10, interval: 0, rotate: 20 },
      },
      yAxis: { type: "value", minInterval: 1 },
      series: [
        {
          name: "Aktif",
          type: "bar",
          data: rows.map((r) => r.aktif),
          itemStyle: { color: "#064e3b", borderRadius: [4, 4, 0, 0] },
        },
        {
          name: "Episode",
          type: "bar",
          data: rows.map((r) => r.episode),
          itemStyle: { color: "#14b8a6", borderRadius: [4, 4, 0, 0] },
        },
      ],
    };
  }, [data?.bangsal_rows]);

  const hba1cOption = useMemo(() => {
    const kpi = data?.kpi;
    return {
      tooltip: { trigger: "item" },
      legend: { bottom: 0, textStyle: { fontSize: 11 } },
      series: [
        {
          type: "pie",
          radius: ["45%", "72%"],
          label: { show: false },
          data: [
            {
              value: kpi?.hba1c_terkontrol ?? 0,
              name: "Terkontrol",
              itemStyle: { color: "#15803d" },
            },
            {
              value: kpi?.hba1c_tinggi ?? 0,
              name: "Tinggi",
              itemStyle: { color: "#dc2626" },
            },
            {
              value: kpi?.hba1c_kosong ?? 0,
              name: "Belum Ada",
              itemStyle: { color: "#94a3b8" },
            },
          ],
        },
      ],
    };
  }, [data?.kpi]);

  const mlBenchmarkOption = useMemo(() => {
    const bm = data?.ml?.benchmark ?? [];
    return {
      tooltip: { trigger: "axis" },
      grid: { left: 10, right: 20, top: 18, bottom: 28, containLabel: true },
      xAxis: { type: "category", data: bm.map((b) => b.model) },
      yAxis: { type: "value", min: 0, max: 1 },
      series: [
        {
          name: "ROC-AUC CV",
          type: "bar",
          data: bm.map((b) => ({
            value: b.roc_auc,
            itemStyle: {
              color: b.terpilih ? "#064e3b" : "#14b8a6",
              borderRadius: [6, 6, 0, 0],
            },
          })),
        },
      ],
    };
  }, [data?.ml?.benchmark]);

  const exportUrl = `/diabetes/export/csv?${new URLSearchParams({
    dari,
    sampai,
    status,
    bangsal,
    flag,
  }).toString()}`;

  const tabs: Array<{ key: TabKey; label: string }> = [
    { key: "triage", label: "Daftar pasien" },
    { key: "analitik", label: "KPI & bangsal" },
    { key: "ml", label: "Analisa ML" },
    { key: "config", label: "Kata kunci & diskusi" },
  ];

  return (
    <div className="space-y-5">
      <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between rounded-2xl border border-outline bg-white p-5 sm:p-6">
        <div>
          <div className="text-[11px] font-bold uppercase tracking-wider text-primary mb-1">
            {data?.siap
              ? `${data.kpi?.aktif_total ?? 0} pasien DM aktif · ${data.kpi?.semua_total ?? 0} total episode`
              : "Draf modul · Siap diskusi"}
          </div>
          <h1 className="text-2xl font-extrabold tracking-tight text-ink">
            Surveilans diabetes
          </h1>
          <p className="mt-1 text-xs text-muted">
            Periode <span className="font-mono">{dari}</span> s/d{" "}
            <span className="font-mono">{sampai}</span>
            {data?.diperbarui && (
              <>
                {" · "}Data ditarik{" "}
                <span className="font-mono">{data.diperbarui}</span>
              </>
            )}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {data?.siap && (
            <a
              href={exportUrl}
              className="inline-flex items-center gap-1.5 rounded-xl border border-outline bg-white px-3.5 py-2 text-xs font-semibold text-ink hover:bg-surface-subtle transition"
            >
              <Download className="h-3.5 w-3.5" />
              Unduh CSV
            </a>
          )}
          <button
            onClick={() => setTab("config")}
            className="inline-flex items-center gap-1.5 rounded-xl bg-accent px-3.5 py-2 text-xs font-bold text-primary hover:brightness-95 transition"
          >
            <FileText className="h-3.5 w-3.5" />
            Bahan Diskusi
          </button>
        </div>
      </section>

      <TabBar active={tab} onChange={setTab} tabs={tabs} />

      {tab !== "config" && (
        <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-6 rounded-2xl border border-outline bg-white p-4">
          <label className="block">
            <span className="mb-1 block text-[10.5px] font-bold uppercase text-muted">
              Dari
            </span>
            <input
              type="date"
              value={dari}
              onChange={(e) => setDari(e.target.value)}
              className="w-full rounded-lg border border-outline px-2.5 py-1.5 text-xs font-mono"
            />
          </label>
          <label className="block">
            <span className="mb-1 block text-[10.5px] font-bold uppercase text-muted">
              Sampai
            </span>
            <input
              type="date"
              value={sampai}
              onChange={(e) => setSampai(e.target.value)}
              className="w-full rounded-lg border border-outline px-2.5 py-1.5 text-xs font-mono"
            />
          </label>
          <label className="block">
            <span className="mb-1 block text-[10.5px] font-bold uppercase text-muted">
              Status
            </span>
            <select
              value={status}
              onChange={(e) =>
                setStatus(e.target.value as "semua" | "aktif" | "pulang")
              }
              className="w-full rounded-lg border border-outline px-2.5 py-1.5 text-xs bg-white"
            >
              <option value="semua">Semua episode</option>
              <option value="aktif">Belum pulang</option>
              <option value="pulang">Sudah pulang</option>
            </select>
          </label>
          <label className="block">
            <span className="mb-1 block text-[10.5px] font-bold uppercase text-muted">
              Bangsal
            </span>
            <select
              value={bangsal}
              onChange={(e) => setBangsal(e.target.value)}
              className="w-full rounded-lg border border-outline px-2.5 py-1.5 text-xs bg-white"
            >
              <option value="">Semua bangsal</option>
              {(data?.bangsal_opsi ?? []).map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="mb-1 block text-[10.5px] font-bold uppercase text-muted">
              Flag Risiko
            </span>
            <select
              value={flag}
              onChange={(e) => setFlag(e.target.value)}
              className="w-full rounded-lg border border-outline px-2.5 py-1.5 text-xs bg-white"
            >
              <option value="">Semua flag</option>
              {Object.entries(data?.flag_label ?? {}).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="mb-1 block text-[10.5px] font-bold uppercase text-muted">
              Cari Cepat
            </span>
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted" />
              <input
                type="text"
                value={cari}
                onChange={(e) => setCari(e.target.value)}
                placeholder="Nama / RM / ICD..."
                className="w-full rounded-lg border border-outline pl-8 pr-2.5 py-1.5 text-xs"
              />
            </div>
          </label>
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {loading && !data ? (
        <div className="h-64 animate-pulse rounded-2xl border border-outline bg-white" />
      ) : data && !data.siap && tab !== "config" ? (
        <div className="rounded-2xl border border-outline bg-white p-6 text-sm text-muted">
          Data surveilans diabetes belum ditarik. Jalankan layanan ETL untuk
          membuat file parquet di <code>data/diabetes/</code>.
        </div>
      ) : tab === "triage" && data ? (
        <div className="space-y-4">
          <div className="grid gap-3 grid-cols-2 lg:grid-cols-5">
            <KpiCard label="Total Episode" value={data.kpi?.status_total ?? 0} />
            <KpiCard label="Hipoglikemia" value={data.kpi?.aktif_hipo ?? 0} tone="danger" />
            <KpiCard label="Hiperglikemia" value={data.kpi?.aktif_hiper ?? 0} tone="warn" />
            <KpiCard label="Belum HbA1c" value={data.kpi?.aktif_belum_hba1c ?? 0} tone="info" />
            <KpiCard
              label="Metformin + Cr"
              value={data.kpi?.aktif_metformin_ginjal ?? 0}
              tone="danger"
            />
          </div>

          <div className="rounded-2xl border border-outline bg-white overflow-hidden">
            <div className="flex items-center justify-between px-4 py-3 border-b border-outline">
              <span className="text-xs font-bold text-ink">
                Daftar Pasien ({rowsTampil.length})
              </span>
              {loading && (
                <span className="text-[11px] text-muted">Memperbarui...</span>
              )}
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-surface-subtle text-[11px] font-bold uppercase text-muted">
                  <tr>
                    <th className="px-4 py-2.5">Pasien</th>
                    <th className="px-3 py-2.5">Bangsal / DPJP</th>
                    <th className="px-3 py-2.5">Lama</th>
                    <th className="px-3 py-2.5">ICD-10</th>
                    <th className="px-3 py-2.5">HbA1c / Gula / Cr</th>
                    <th className="px-3 py-2.5">Billing</th>
                    <th className="px-4 py-2.5">Flag Risiko</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-outline/60">
                  {rowsTampil.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-8 text-center text-muted">
                        Tidak ada pasien sesuai filter saat ini.
                      </td>
                    </tr>
                  ) : (
                    rowsTampil.map((r) => (
                      <tr key={r.no_rawat} className="hover:bg-surface/60">
                        <td className="px-4 py-3">
                          <div className="font-semibold text-ink">
                            {r.nm_tampil}
                          </div>
                          <div className="font-mono text-[11px] text-muted">
                            {r.no_rkm_medis} · {r.jk} · {r.umur} {r.stts_umur}
                          </div>
                        </td>
                        <td className="px-3 py-3">
                          <div className="font-medium text-ink">{r.nm_bangsal}</div>
                          <div className="text-[11px] text-muted">{r.nm_dokter}</div>
                        </td>
                        <td className="px-3 py-3 font-mono whitespace-nowrap">
                          <div>{r.lama} hr</div>
                          <span
                            className={`text-[10.5px] font-sans font-semibold ${
                              r.aktif ? "text-emerald-700" : "text-muted"
                            }`}
                          >
                            {r.aktif ? "Aktif" : "Pulang"}
                          </span>
                        </td>
                        <td className="px-3 py-3 font-mono text-[11px]">
                          {r.icd_dm}
                        </td>
                        <td className="px-3 py-3 font-mono text-[11px] whitespace-nowrap">
                          <div>HbA1c: {r.hba1c ?? "-"}</div>
                          <div>Gula: {r.gula ?? "-"}</div>
                          <div>Cr: {r.kreatinin ?? "-"}</div>
                        </td>
                        <td className="px-3 py-3 font-mono text-[11px] whitespace-nowrap">
                          {r.billing > 0 ? formatRp(r.billing) : "-"}
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex flex-wrap gap-1">
                            {r.flags.length === 0 ? (
                              <span className="text-muted">-</span>
                            ) : (
                              r.flags.map((f) => (
                                <span
                                  key={f}
                                  className={`rounded-full border px-2 py-0.5 text-[10.5px] font-semibold ${
                                    FLAG_STYLE[f] ??
                                    "bg-slate-50 text-slate-700 border-slate-200"
                                  }`}
                                >
                                  {data.flag_label[f] ?? f}
                                </span>
                              ))
                            )}
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : tab === "analitik" && data ? (
        <div className="space-y-4">
          <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
            <KpiCard label="AvLOS DM" value={`${data.kpi?.alos_dm ?? 0} hr`} />
            <KpiCard
              label="Readmisi 28 Hr"
              value={`${data.kpi?.readmisi_pct ?? 0}%`}
              tone="warn"
            />
            <KpiCard
              label="Total Billing"
              value={formatRp(data.kpi?.total_billing ?? 0)}
            />
            <KpiCard
              label="Rata-rata Billing"
              value={formatRp(data.kpi?.rata_billing ?? 0)}
            />
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <div className="lg:col-span-2 rounded-2xl border border-outline bg-white p-4">
              <h2 className="mb-2 text-sm font-bold text-ink">
                Distribusi Episode per Bangsal
              </h2>
              <EChart option={bangsalOption} height={300} />
            </div>
            <div className="rounded-2xl border border-outline bg-white p-4">
              <h2 className="mb-2 text-sm font-bold text-ink">Status HbA1c</h2>
              <EChart option={hba1cOption} height={300} />
            </div>
          </div>

          <div className="rounded-2xl border border-outline bg-white overflow-hidden">
            <div className="px-4 py-3 border-b border-outline text-sm font-bold text-ink">
              Variasi Biaya &amp; Lama Rawat per ICD-10 DM
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-surface-subtle text-[11px] font-bold uppercase text-muted">
                  <tr>
                    <th className="px-4 py-2.5">ICD-10</th>
                    <th className="px-3 py-2.5">Kasus</th>
                    <th className="px-3 py-2.5">LOS (min / rata / max)</th>
                    <th className="px-3 py-2.5">Biaya Rata-rata</th>
                    <th className="px-3 py-2.5">Biaya / Hari</th>
                    <th className="px-4 py-2.5">Rasio Max/Min</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-outline/60 font-mono">
                  {(data.icd_variasi_rows ?? []).map((row) => (
                    <tr key={row.icd} className="hover:bg-surface/60">
                      <td className="px-4 py-2.5 font-semibold text-primary">
                        {row.icd}
                      </td>
                      <td className="px-3 py-2.5">{row.kasus}</td>
                      <td className="px-3 py-2.5">
                        {row.los_min} / {row.los_rata} / {row.los_max} hr
                      </td>
                      <td className="px-3 py-2.5">{formatRp(row.biaya_rata)}</td>
                      <td className="px-3 py-2.5">
                        {formatRp(row.biaya_per_hari_rata)}
                      </td>
                      <td className="px-4 py-2.5">{row.rasio_max_min}x</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : tab === "ml" && data ? (
        <div className="space-y-4">
          {!data.ml?.tersedia ? (
            <div className="rounded-2xl border border-outline bg-white p-6 text-sm text-muted">
              {data.ml?.alasan || "Data belum cukup untuk menjalankan model ML."}
            </div>
          ) : (
            <>
              <div className="grid gap-3 grid-cols-2 lg:grid-cols-3">
                <KpiCard label="Sampel ML" value={data.ml.n_sampel} />
                <KpiCard
                  label="Ambang Rawat Panjang"
                  value={`≥ ${data.ml.target_los} hr`}
                />
                <KpiCard
                  label="Model Terbaik"
                  value={data.ml.model_terbaik}
                  tone="info"
                />
              </div>

              <div className="grid gap-4 lg:grid-cols-2">
                <div className="rounded-2xl border border-outline bg-white p-4">
                  <h2 className="mb-2 text-sm font-bold text-ink">
                    Benchmark Model (ROC-AUC 5-Fold CV)
                  </h2>
                  <EChart option={mlBenchmarkOption} height={260} />
                </div>
                <div className="rounded-2xl border border-outline bg-white p-4">
                  <h2 className="mb-3 text-sm font-bold text-ink">
                    Klaster Profil Pasien (KMeans)
                  </h2>
                  <div className="space-y-2.5">
                    {data.ml.klaster.map((k) => (
                      <div
                        key={k.id}
                        className="rounded-xl border border-outline bg-surface p-3 text-xs"
                      >
                        <div className="flex items-center justify-between font-bold text-ink">
                          <span>{k.nama}</span>
                          <span className="font-mono text-primary">
                            {k.jumlah} pasien
                          </span>
                        </div>
                        <div className="mt-1 flex flex-wrap gap-3 font-mono text-[11px] text-muted">
                          <span>LOS: {k.rata_lama} hr</span>
                          <span>Gula: {k.rata_gula ?? "-"}</span>
                          <span>Cr: {k.rata_kreatinin ?? "-"}</span>
                          <span>Insulin: {k.pct_insulin}%</span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </>
          )}
        </div>
      ) : tab === "config" && data ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="rounded-2xl border border-outline bg-white p-5 space-y-2 text-xs">
            <h2 className="text-sm font-bold text-ink mb-2">
              Kode ICD-10 &amp; Kata Kunci Lab
            </h2>
            <div>
              <strong>ICD-10 Diabetes:</strong>{" "}
              <span className="font-mono">
                {data.cfg.icd10_diabetes.join(", ")}
              </span>
            </div>
            <div>
              <strong>ICD-10 Kehamilan:</strong>{" "}
              <span className="font-mono">
                {data.cfg.icd10_kehamilan.join(", ")}
              </span>
            </div>
            <div>
              <strong>HbA-1c:</strong>{" "}
              <span className="font-mono">{data.cfg.lab_hba1c.join(", ")}</span>
            </div>
            <div>
              <strong>Gula Darah:</strong>{" "}
              <span className="font-mono">{data.cfg.lab_gula.join(", ")}</span>
            </div>
            <div>
              <strong>Kreatinin:</strong>{" "}
              <span className="font-mono">
                {data.cfg.lab_kreatinin.join(", ")}
              </span>
            </div>
            <div>
              <strong>eGFR:</strong>{" "}
              <span className="font-mono">{data.cfg.lab_egfr.join(", ")}</span>
            </div>
          </div>

          <div className="rounded-2xl border border-outline bg-white p-5 space-y-2 text-xs">
            <h2 className="text-sm font-bold text-ink mb-2">
              Ambang Batas Klinis (Draf)
            </h2>
            <ConfigRow label="Hipoglikemia" value={`< ${data.cfg.gula_hipo} mg/dL`} />
            <ConfigRow label="Hiperglikemia" value={`≥ ${data.cfg.gula_hiper} mg/dL`} />
            <ConfigRow label="Target HbA-1c" value={`< ${data.cfg.hba1c_target}%`} />
            <ConfigRow label="Kandidat DM HbA-1c" value={`≥ ${data.cfg.hba1c_dx}%`} />
            <ConfigRow
              label="Peringatan Metformin + Cr"
              value={`≥ ${data.cfg.kreatinin_warn} mg/dL`}
            />
            <ConfigRow
              label="Rentang ETL / Readmisi"
              value={`${data.cfg.etl_days} hr / ≤ ${data.cfg.readmission_days} hr`}
            />
            <ConfigRow
              label="Samarkan nama pasien"
              value={data.cfg.mask_nama ? "Ya" : "Tidak"}
            />
          </div>

          <div className="lg:col-span-2 rounded-2xl border border-outline bg-white p-5 space-y-2 text-xs">
            <h2 className="text-sm font-bold text-ink mb-2">Kata Kunci Obat</h2>
            <div>
              <strong>Insulin:</strong>{" "}
              <span className="font-mono">
                {data.cfg.obat_insulin.join(", ")}
              </span>
            </div>
            <div>
              <strong>Metformin:</strong>{" "}
              <span className="font-mono">
                {data.cfg.obat_metformin.join(", ")}
              </span>
            </div>
            <div>
              <strong>OAD lain:</strong>{" "}
              <span className="font-mono">
                {data.cfg.obat_oad_lain.join(", ")}
              </span>
            </div>
            <div>
              <strong>Steroid:</strong>{" "}
              <span className="font-mono">
                {data.cfg.obat_steroid.join(", ")}
              </span>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function ConfigRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between py-1 border-b border-outline/50 last:border-0">
      <span className="text-muted">{label}</span>
      <span className="font-mono font-semibold text-ink">{value}</span>
    </div>
  );
}
