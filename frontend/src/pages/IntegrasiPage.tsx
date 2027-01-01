import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { Trash2 } from "lucide-react";
import { apiCachePeek, apiFetch } from "../api";
import { EChart } from "../components/EChart";
import {
  DataTable,
  DateFilterBar,
  KpiCard,
  PageHeader,
  TabBar,
  defaultRange,
  formatNum,
  formatRp,
} from "../components/Ui";

type Tab = "ringkasan" | "farmasi" | "keputusan";

export function IntegrasiPage() {
  const init = useMemo(() => defaultRange(30), []);
  const [tab, setTab] = useState<Tab>("ringkasan");
  const [dari, setDari] = useState(init.dari);
  const [sampai, setSampai] = useState(init.sampai);
  const [data, setData] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [masalah, setMasalah] = useState("");
  const [keputusan, setKeputusan] = useState("");
  const [pic, setPic] = useState("");
  const [dimensi, setDimensi] = useState("Klinis × Keuangan");

  const loadData = useCallback(() => {
    const controller = new AbortController();
    const qs = new URLSearchParams({ tab, dari, sampai });
    const url = `/api/integrasi?${qs.toString()}`;
    const cached = apiCachePeek<Record<string, any>>(url);
    if (cached) setData(cached);
    setLoading(!cached);
    setError("");
    apiFetch<Record<string, any>>(url, {
      signal: controller.signal,
    })
      .then(setData)
      .catch((err: unknown) => {
        if ((err as { name?: string })?.name !== "AbortError") {
          setError(err instanceof Error ? err.message : "Gagal memuat data.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [tab, dari, sampai]);

  useEffect(() => loadData(), [loadData]);

  const poliOption = useMemo(() => {
    const rows: Array<Record<string, any>> = (data?.poli_rows ?? []).slice(0, 10);
    return {
      tooltip: { trigger: "axis" },
      grid: { left: 10, right: 16, top: 18, bottom: 38, containLabel: true },
      xAxis: {
        type: "category",
        data: rows.map((r) => r.nm_poli),
        axisLabel: { fontSize: 10, rotate: 20 },
      },
      yAxis: { type: "value" },
      series: [
        {
          name: "Billing (Rp)",
          type: "bar",
          data: rows.map((r) => r.billing ?? 0),
          itemStyle: { color: "#064e3b", borderRadius: [4, 4, 0, 0] },
        },
      ],
    };
  }, [data?.poli_rows]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!masalah.trim() || !keputusan.trim()) return;
    await apiFetch("/api/integrasi/keputusan", {
      method: "POST",
      body: JSON.stringify({
        tanggal_rapat: data?.today_iso ?? sampai,
        dimensi,
        masalah,
        keputusan,
        pic,
      }),
    });
    setMasalah("");
    setKeputusan("");
    setPic("");
    loadData();
  };

  const handleDelete = async (id: number) => {
    await apiFetch(`/api/integrasi/keputusan/${id}`, { method: "DELETE" });
    loadData();
  };

  const kpi = data?.kpi ?? {};

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="INTEGRASI · LINTAS UNIT"
        title="Lintas unit"
        subtitle={`Periode ${dari} s/d ${sampai}${
          data?.diperbarui ? ` · Data ditarik ${data.diperbarui}` : ""
        }`}
        csvUrl={`/integrasi/export/csv?dari=${dari}&sampai=${sampai}`}
      />

      <TabBar
        active={tab}
        onChange={setTab}
        tabs={[
          { key: "ringkasan", label: "Ringkasan & Poli" },
          { key: "farmasi", label: "Risiko Stok Obat" },
          { key: "keputusan", label: "Catatan Keputusan" },
        ]}
      />

      <DateFilterBar
        dari={dari}
        sampai={sampai}
        onDari={setDari}
        onSampai={setSampai}
      />

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {data && !data.siap ? (
        <div className="rounded-2xl border border-outline bg-white p-6 text-sm text-muted">
          Data integrasi belum tersedia. Jalankan ETL terlebih dahulu.
        </div>
      ) : tab === "ringkasan" ? (
        <div className="space-y-4">
          <div className="grid gap-3 grid-cols-2 lg:grid-cols-5">
            <KpiCard label="Kunjungan" value={formatNum(kpi.total_kunjungan)} loading={loading && !data} />
            <KpiCard
              label="Pembatalan"
              value={`${kpi.batal_pct ?? 0}%`}
              sub={`${formatNum(kpi.total_batal)} batal`}
              tone="warn"
              loading={loading && !data}
            />
            <KpiCard label="Total Billing" value={formatRp(kpi.total_billing)} loading={loading && !data} />
            <KpiCard
              label="Belum Billing"
              value={formatNum(kpi.total_belum_billing)}
              tone="danger"
              loading={loading && !data}
            />
            <KpiCard
              label="BOR RS"
              value={`${kpi.bor_rs ?? 0}%`}
              sub={`${kpi.total_tt ?? 0} TT`}
              tone="info"
              loading={loading && !data}
            />
          </div>

          <div className="rounded-2xl border border-outline bg-white p-4">
            <h2 className="mb-2 text-sm font-bold text-ink">
              Top 10 Poliklinik berdasarkan Billing
            </h2>
            {loading && !data ? (
              <div className="h-[280px] rounded-xl shimmer" />
            ) : (
              <EChart option={poliOption} height={280} />
            )}
          </div>

          <DataTable
            title="Ringkasan per Poliklinik"
            loading={loading}
            rows={data?.poli_rows ?? []}
            columns={[
              { key: "nm_poli", label: "Poliklinik" },
              { key: "kunjungan", label: "Kunjungan", mono: true, align: "right" },
              { key: "batal", label: "Batal", mono: true, align: "right" },
              {
                key: "batal_pct",
                label: "% Batal",
                mono: true,
                align: "right",
                render: (r) => `${r.batal_pct ?? 0}%`,
              },
              { key: "belum_billing", label: "Unbilled", mono: true, align: "right" },
              {
                key: "billing",
                label: "Total Billing",
                mono: true,
                align: "right",
                render: (r) => formatRp(Number(r.billing ?? 0)),
              },
            ]}
          />
        </div>
      ) : tab === "farmasi" ? (
        <DataTable
          title="Pemakaian & Risiko Stok Obat"
          loading={loading}
          rows={data?.stok_kritis ?? []}
          columns={[
            { key: "kode_brng", label: "Kode", mono: true },
            { key: "nama_brng", label: "Nama Obat" },
            { key: "stok", label: "Stok", mono: true, align: "right" },
            {
              key: "pakai_harian",
              label: "Pakai/Hari",
              mono: true,
              align: "right",
            },
            {
              key: "hari_habis",
              label: "Est. Habis (hr)",
              mono: true,
              align: "right",
            },
          ]}
        />
      ) : (
        <div className="space-y-4">
          <form
            onSubmit={handleSubmit}
            className="rounded-2xl border border-outline bg-white p-5 space-y-3"
          >
            <h2 className="text-sm font-bold text-ink">
              Tambah Catatan Keputusan Rapat
            </h2>
            <div className="grid gap-3 sm:grid-cols-2">
              <select
                value={dimensi}
                onChange={(e) => setDimensi(e.target.value)}
                className="rounded-lg border border-outline px-3 py-2 text-xs bg-white"
              >
                {(data?.dimensi_list ?? ["Klinis × Keuangan"]).map((d: string) => (
                  <option key={d} value={d}>
                    {d}
                  </option>
                ))}
              </select>
              <input
                type="text"
                value={pic}
                onChange={(e) => setPic(e.target.value)}
                placeholder="PIC / Penanggung jawab"
                className="rounded-lg border border-outline px-3 py-2 text-xs"
              />
            </div>
            <textarea
              required
              rows={2}
              value={masalah}
              onChange={(e) => setMasalah(e.target.value)}
              placeholder="Masalah / temuan..."
              className="w-full rounded-lg border border-outline px-3 py-2 text-xs"
            />
            <textarea
              required
              rows={2}
              value={keputusan}
              onChange={(e) => setKeputusan(e.target.value)}
              placeholder="Keputusan / tindak lanjut..."
              className="w-full rounded-lg border border-outline px-3 py-2 text-xs"
            />
            <button
              type="submit"
              className="rounded-xl bg-primary px-4 py-2 text-xs font-semibold text-white hover:bg-primary-soft transition"
            >
              Simpan Keputusan
            </button>
          </form>

          <DataTable
            title="Daftar Keputusan"
            loading={loading}
            rows={data?.keputusan_list ?? []}
            columns={[
              { key: "tanggal_rapat", label: "Tanggal", mono: true },
              { key: "dimensi", label: "Dimensi" },
              { key: "masalah", label: "Masalah" },
              { key: "keputusan", label: "Keputusan" },
              { key: "pic", label: "PIC" },
              { key: "status", label: "Status" },
              {
                key: "id",
                label: "",
                render: (r) => (
                  <button
                    onClick={() => handleDelete(Number(r.id))}
                    className="rounded-lg p-1 text-red-600 hover:bg-red-50"
                    title="Hapus"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                ),
              },
            ]}
          />
        </div>
      )}
    </div>
  );
}
