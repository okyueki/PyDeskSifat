import { useEffect, useMemo, useState } from "react";
import { apiCachePeek, apiFetch } from "../api";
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

type Tab = "poli" | "carabayar" | "diagnosa" | "rvp" | "anggaran" | "jurnal";

export function KeuanganPage() {
  const init = useMemo(() => defaultRange(30), []);
  const [tab, setTab] = useState<Tab>("poli");
  const [dari, setDari] = useState(init.dari);
  const [sampai, setSampai] = useState(init.sampai);
  const [data, setData] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    const qs = new URLSearchParams({ tab, dari, sampai });
    const url = `/api/keuangan?${qs.toString()}`;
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

  const kpi = data?.kpi ?? {};

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="KEUANGAN"
        title="Keuangan"
        subtitle={`Periode ${dari} s/d ${sampai}${
          data?.diperbarui ? ` · Data ditarik ${data.diperbarui}` : ""
        }`}
        csvUrl={`/keuangan/export/csv?tab=${tab}&dari=${dari}&sampai=${sampai}`}
      />

      <TabBar
        active={tab}
        onChange={setTab}
        tabs={[
          { key: "poli", label: "Poliklinik" },
          { key: "carabayar", label: "Cara Bayar" },
          { key: "diagnosa", label: "Diagnosa" },
          { key: "rvp", label: "RVP BPJS" },
          { key: "anggaran", label: "Anggaran" },
          { key: "jurnal", label: "Jurnal & Kasir" },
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

      <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
        <KpiCard label="Total Billing" value={formatRp(kpi.total_billing)} loading={loading && !data} />
        <KpiCard
          label="Belum Billing"
          value={formatNum(kpi.total_belum_billing)}
          tone="danger"
          loading={loading && !data}
        />
        <KpiCard label="Obat / Kunjungan" value={formatRp(kpi.obat_per_kunjungan)} loading={loading && !data} />
        <KpiCard
          label="Total Kunjungan"
          value={formatNum(kpi.total_kunjungan)}
          sub={`Batal ${kpi.batal_pct ?? 0}%`}
          loading={loading && !data}
        />
      </div>

      {data && !data.siap ? (
        <div className="rounded-2xl border border-outline bg-white p-6 text-sm text-muted">
          Data keuangan belum tersedia. Jalankan ETL terlebih dahulu.
        </div>
      ) : tab === "poli" ? (
        <DataTable
          title="Billing per Poliklinik"
          loading={loading}
          rows={data?.poli_rows ?? []}
          columns={[
            { key: "nm_poli", label: "Poliklinik" },
            { key: "kunjungan", label: "Kunjungan", mono: true, align: "right" },
            { key: "belum_billing", label: "Unbilled", mono: true, align: "right" },
            {
              key: "billing",
              label: "Total Billing",
              mono: true,
              align: "right",
              render: (r) => formatRp(Number(r.billing ?? 0)),
            },
            {
              key: "rata_biaya",
              label: "Rata / Pasien",
              mono: true,
              align: "right",
              render: (r) => formatRp(Number(r.rata_biaya ?? 0)),
            },
          ]}
        />
      ) : tab === "carabayar" ? (
        <DataTable
          title="Komposisi Cara Bayar"
          loading={loading}
          rows={data?.pj_rows ?? []}
          columns={[
            { key: "png_jawab", label: "Penjamin / Cara Bayar" },
            { key: "kunjungan", label: "Kunjungan", mono: true, align: "right" },
            {
              key: "billing",
              label: "Total Billing",
              mono: true,
              align: "right",
              render: (r) => formatRp(Number(r.billing ?? 0)),
            },
          ]}
        />
      ) : tab === "diagnosa" ? (
        <DataTable
          title="Top Diagnosa vs Nilai Transaksi"
          loading={loading}
          rows={data?.diag_rows ?? []}
          columns={[
            { key: "kd_penyakit", label: "ICD-10", mono: true },
            { key: "nm_penyakit", label: "Diagnosa" },
            { key: "kasus", label: "Kasus", mono: true, align: "right" },
            {
              key: "billing",
              label: "Total Billing",
              mono: true,
              align: "right",
              render: (r) => formatRp(Number(r.billing ?? 0)),
            },
          ]}
        />
      ) : tab === "rvp" ? (
        <DataTable
          title="RVP Klaim BPJS"
          loading={loading}
          rows={data?.rvp?.rows ?? []}
          columns={[
            { key: "no_rawat", label: "No Rawat", mono: true },
            { key: "tgl", label: "Tanggal", mono: true },
            {
              key: "tarif_rs",
              label: "Tarif RS",
              mono: true,
              align: "right",
              render: (r) => formatRp(Number(r.tarif_rs ?? 0)),
            },
            {
              key: "tarif_inacbg",
              label: "INA-CBG",
              mono: true,
              align: "right",
              render: (r) => formatRp(Number(r.tarif_inacbg ?? 0)),
            },
            {
              key: "dibayar",
              label: "Dibayar",
              mono: true,
              align: "right",
              render: (r) => formatRp(Number(r.dibayar ?? 0)),
            },
            {
              key: "selisih",
              label: "Selisih",
              mono: true,
              align: "right",
              render: (r) => formatRp(Number(r.selisih ?? 0)),
            },
          ]}
        />
      ) : tab === "anggaran" ? (
        <div className="space-y-4">
          <div className="grid gap-3 grid-cols-2 lg:grid-cols-3">
            <KpiCard
              label="Total Diajukan"
              value={formatRp(data?.anggaran?.total_ajuan)}
            />
            <KpiCard
              label="Total Disetujui"
              value={formatRp(data?.anggaran?.total_setuju)}
              tone="ok"
            />
            <KpiCard
              label="Total Pengeluaran"
              value={formatRp(data?.anggaran?.total_keluar)}
              tone="warn"
            />
          </div>
          <DataTable
            title="Pengajuan Biaya per Departemen"
            loading={loading}
            rows={data?.anggaran?.dept_rows ?? []}
            columns={[
              { key: "departemen", label: "Departemen" },
              {
                key: "diajukan",
                label: "Diajukan",
                mono: true,
                align: "right",
                render: (r) => formatRp(Number(r.diajukan ?? 0)),
              },
              {
                key: "disetujui",
                label: "Disetujui",
                mono: true,
                align: "right",
                render: (r) => formatRp(Number(r.disetujui ?? 0)),
              },
            ]}
          />
          <DataTable
            title="Realisasi Pengeluaran per Kategori"
            loading={loading}
            rows={data?.anggaran?.kat_rows ?? []}
            columns={[
              { key: "kategori", label: "Kategori" },
              {
                key: "total",
                label: "Total",
                mono: true,
                align: "right",
                render: (r) => formatRp(Number(r.total ?? 0)),
              },
            ]}
          />
        </div>
      ) : (
        <DataTable
          title="Jurnal Tidak Seimbang"
          loading={loading}
          rows={data?.jurnal?.selisih_rows ?? []}
          columns={[
            { key: "no_jurnal", label: "No Jurnal", mono: true },
            { key: "tgl", label: "Tanggal", mono: true },
            { key: "keterangan", label: "Keterangan" },
            {
              key: "debet",
              label: "Debet",
              mono: true,
              align: "right",
              render: (r) => formatRp(Number(r.debet ?? 0)),
            },
            {
              key: "kredit",
              label: "Kredit",
              mono: true,
              align: "right",
              render: (r) => formatRp(Number(r.kredit ?? 0)),
            },
            {
              key: "selisih",
              label: "Selisih",
              mono: true,
              align: "right",
              render: (r) => formatRp(Number(r.selisih ?? 0)),
            },
          ]}
        />
      )}
    </div>
  );
}
