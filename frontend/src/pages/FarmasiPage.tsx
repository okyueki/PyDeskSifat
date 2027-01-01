import { useEffect, useState } from "react";
import { apiCachePeek, apiFetch } from "../api";
import {
  DataTable,
  KpiCard,
  PageHeader,
  TabBar,
  formatNum,
  formatRp,
} from "../components/Ui";

type Tab =
  | "ringkasan"
  | "fefo"
  | "supplier"
  | "opname"
  | "deadstock"
  | "depo"
  | "abc"
  | "narkotika"
  | "hpp"
  | "stagnant";

const TAB_COLUMNS: Record<
  Tab,
  Array<{
    key: string;
    label: string;
    mono?: boolean;
    align?: "left" | "right";
    render?: (r: Record<string, unknown>) => string;
  }>
> = {
  ringkasan: [
    { key: "kode_brng", label: "Kode", mono: true },
    { key: "nama_brng", label: "Nama Obat" },
    { key: "status_stok", label: "Status" },
    { key: "stok", label: "Stok", mono: true, align: "right" },
    { key: "stok_min", label: "Min", mono: true, align: "right" },
    {
      key: "nilai_kurang",
      label: "Est. Kurang",
      mono: true,
      align: "right",
      render: (r) => formatRp(Number(r.nilai_kurang ?? 0)),
    },
  ],
  fefo: [
    { key: "kode_brng", label: "Kode", mono: true },
    { key: "nama_brng", label: "Nama Obat" },
    { key: "no_batch", label: "Batch", mono: true },
    { key: "tgl_kadaluarsa", label: "Tgl ED", mono: true },
    { key: "sisa_hari", label: "Sisa Hari", mono: true, align: "right" },
    {
      key: "nilai",
      label: "Nilai",
      mono: true,
      align: "right",
      render: (r) => formatRp(Number(r.nilai ?? 0)),
    },
  ],
  supplier: [
    { key: "nama_suplier", label: "Supplier" },
    { key: "jml_sp", label: "SP", mono: true, align: "right" },
    { key: "jml_item", label: "Item", mono: true, align: "right" },
    {
      key: "ketepatan_pct",
      label: "Ketepatan",
      mono: true,
      align: "right",
      render: (r) => `${r.ketepatan_pct ?? 0}%`,
    },
    { key: "lead_rata", label: "Lead Time (hr)", mono: true, align: "right" },
  ],
  opname: [
    { key: "tanggal", label: "Tanggal", mono: true },
    { key: "nama_brng", label: "Nama Obat" },
    { key: "kd_bangsal", label: "Depo", mono: true },
    { key: "selisih", label: "Selisih", mono: true, align: "right" },
    {
      key: "nomihilang",
      label: "Hilang (Rp)",
      mono: true,
      align: "right",
      render: (r) => formatRp(Number(r.nomihilang ?? 0)),
    },
  ],
  deadstock: [
    { key: "kode_brng", label: "Kode", mono: true },
    { key: "nama_brng", label: "Nama Obat" },
    { key: "stok", label: "Stok", mono: true, align: "right" },
    { key: "tgl_terakhir", label: "Gerak Terakhir", mono: true },
    { key: "hari_diam", label: "Hari Diam", mono: true, align: "right" },
    {
      key: "nilai",
      label: "Nilai",
      mono: true,
      align: "right",
      render: (r) => formatRp(Number(r.nilai ?? 0)),
    },
  ],
  depo: [
    { key: "kd_bangsal", label: "Kode", mono: true },
    { key: "nm_bangsal", label: "Depo" },
    { key: "jml_item", label: "Item", mono: true, align: "right" },
    { key: "item_kosong", label: "Kosong", mono: true, align: "right" },
    {
      key: "nilai_stok",
      label: "Nilai Stok",
      mono: true,
      align: "right",
      render: (r) => formatRp(Number(r.nilai_stok ?? 0)),
    },
  ],
  abc: [
    { key: "kode_brng", label: "Kode", mono: true },
    { key: "nama_brng", label: "Nama Obat" },
    { key: "jml", label: "Qty Pakai", mono: true, align: "right" },
    {
      key: "nilai",
      label: "Nilai",
      mono: true,
      align: "right",
      render: (r) => formatRp(Number(r.nilai ?? 0)),
    },
    { key: "kelas_abc", label: "ABC" },
    { key: "kecepatan", label: "Kecepatan" },
  ],
  narkotika: [
    { key: "kode_brng", label: "Kode", mono: true },
    { key: "nama_brng", label: "Nama Obat" },
    { key: "golongan", label: "Golongan" },
    { key: "stok", label: "Stok", mono: true, align: "right" },
    { key: "status_stok", label: "Status" },
  ],
  hpp: [
    { key: "kode_brng", label: "Kode", mono: true },
    { key: "nama_brng", label: "Nama Obat" },
    { key: "stok_awal_qty", label: "Awal", mono: true, align: "right" },
    { key: "qty_beli", label: "Beli", mono: true, align: "right" },
    { key: "stok_akhir_qty", label: "Akhir", mono: true, align: "right" },
    {
      key: "hpp_rp",
      label: "HPP (Rp)",
      mono: true,
      align: "right",
      render: (r) => formatRp(Number(r.hpp_rp ?? 0)),
    },
  ],
  stagnant: [
    { key: "kode_brng", label: "Kode", mono: true },
    { key: "nama_brng", label: "Nama Obat" },
    { key: "sisa_stok", label: "Sisa Stok", mono: true, align: "right" },
    { key: "keluar_90", label: "Keluar 90 Hr", mono: true, align: "right" },
    { key: "rasio", label: "Rasio", mono: true, align: "right" },
    {
      key: "nilai_mandek_rp",
      label: "Modal Mandek",
      mono: true,
      align: "right",
      render: (r) => formatRp(Number(r.nilai_mandek_rp ?? 0)),
    },
  ],
};

export function FarmasiPage() {
  const [tab, setTab] = useState<Tab>("ringkasan");
  const [halaman, setHalaman] = useState(1);
  const [cari, setCari] = useState("");
  const [data, setData] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    const qs = new URLSearchParams({
      tab,
      halaman: String(halaman),
      cari,
    });
    const url = `/api/farmasi?${qs.toString()}`;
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
  }, [tab, halaman, cari]);

  const kpi = data?.kpi ?? {};

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="PKPO · FARMASI"
        title="Farmasi"
        subtitle={
          data?.diperbarui ? `Data ditarik ${data.diperbarui}` : "Logistik & stok farmasi"
        }
        csvUrl={`/farmasi/export/csv?tab=${tab}&cari=${encodeURIComponent(cari)}`}
      />

      <TabBar
        active={tab}
        onChange={(k) => {
          setTab(k);
          setHalaman(1);
        }}
        tabs={[
          { key: "ringkasan", label: "Darurat Stok" },
          { key: "fefo", label: "FEFO / ED" },
          { key: "supplier", label: "Supplier" },
          { key: "opname", label: "Opname" },
          { key: "deadstock", label: "Dead Stock" },
          { key: "depo", label: "Per Depo" },
          { key: "abc", label: "ABC Moving" },
          { key: "narkotika", label: "Narkotika" },
          { key: "hpp", label: "HPP" },
          { key: "stagnant", label: "Stagnant" },
        ]}
      />

      <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
        <KpiCard label="Darurat Stok" value={formatNum(kpi.jml_darurat)} tone="danger" loading={loading && !data} />
        <KpiCard label="Batch FEFO" value={formatNum(kpi.jml_fefo)} tone="warn" loading={loading && !data} />
        <KpiCard
          label="Dead Stock"
          value={kpi.jml_dead === null ? "-" : formatNum(kpi.jml_dead)}
          sub={kpi.nilai_dead ? formatRp(kpi.nilai_dead) : undefined}
          loading={loading && !data}
        />
        <KpiCard label="Nilai Aset" value={formatRp(kpi.nilai_aset)} tone="ok" loading={loading && !data} />
      </div>

      {(tab === "depo" || tab === "hpp" || tab === "stagnant") && (
        <div className="rounded-2xl border border-outline bg-white p-4">
          <input
            type="text"
            value={cari}
            onChange={(e) => {
              setCari(e.target.value);
              setHalaman(1);
            }}
            placeholder="Cari kode atau nama obat..."
            className="w-full max-w-sm rounded-lg border border-outline px-3 py-1.5 text-xs"
          />
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {data && !data.siap ? (
        <div className="rounded-2xl border border-outline bg-white p-6 text-sm text-muted">
          Data farmasi belum tersedia. Jalankan ETL terlebih dahulu.
        </div>
      ) : (
        <div className="space-y-3">
          <DataTable
            title={`Data ${tab.toUpperCase()} (Total ${data?.total ?? 0})`}
            loading={loading}
            rows={data?.baris ?? []}
            columns={TAB_COLUMNS[tab]}
          />
          {data && data.jumlah_halaman > 1 && (
            <div className="flex items-center justify-end gap-2 text-xs">
              <button
                disabled={halaman <= 1}
                onClick={() => setHalaman((p) => Math.max(1, p - 1))}
                className="rounded-lg border border-outline bg-white px-3 py-1.5 disabled:opacity-50"
              >
                Sebelumnya
              </button>
              <span className="font-mono text-muted">
                Hal {data.halaman} / {data.jumlah_halaman}
              </span>
              <button
                disabled={halaman >= data.jumlah_halaman}
                onClick={() => setHalaman((p) => p + 1)}
                className="rounded-lg border border-outline bg-white px-3 py-1.5 disabled:opacity-50"
              >
                Berikutnya
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
