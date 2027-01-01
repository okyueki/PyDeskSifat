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
} from "../components/Ui";

type Tab = "keluar" | "masuk" | "kontrol" | "petugas";

export function RujukanPage() {
  const init = useMemo(() => defaultRange(90), []);
  const [tab, setTab] = useState<Tab>("keluar");
  const [dari, setDari] = useState(init.dari);
  const [sampai, setSampai] = useState(init.sampai);
  const [kat, setKat] = useState("");
  const [data, setData] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    const qs = new URLSearchParams({ tab, dari, sampai, kat });
    const url = `/api/rujukan?${qs.toString()}`;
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
  }, [tab, dari, sampai, kat]);

  const kpi = data?.kpi ?? {};

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="SEP & RUJUKAN"
        title="SEP & rujukan"
        subtitle={`Periode ${dari} s/d ${sampai}${
          data?.diperbarui ? ` · Data ditarik ${data.diperbarui}` : ""
        }`}
        csvUrl={`/rujukan/export/csv?tab=${tab}&dari=${dari}&sampai=${sampai}&kat=${kat}`}
      />

      <TabBar
        active={tab}
        onChange={setTab}
        tabs={[
          { key: "keluar", label: "Rujukan Keluar" },
          { key: "masuk", label: "Rujukan Masuk" },
          { key: "kontrol", label: "Kepatuhan Kontrol" },
          { key: "petugas", label: "Audit Petugas SEP" },
        ]}
      />

      <DateFilterBar
        dari={dari}
        sampai={sampai}
        onDari={setDari}
        onSampai={setSampai}
        extra={
          tab === "keluar" && (
            <label className="block">
              <span className="mb-1 block text-[10.5px] font-bold uppercase text-muted">
                Kategori Faskes
              </span>
              <select
                value={kat}
                onChange={(e) => setKat(e.target.value)}
                className="rounded-lg border border-outline px-2.5 py-1.5 text-xs bg-white"
              >
                <option value="">Semua</option>
                <option value="rs">Rumah Sakit</option>
                <option value="fktp">FKTP</option>
              </select>
            </label>
          )
        }
      />

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {data && !data.siap ? (
        <div className="rounded-2xl border border-outline bg-white p-6 text-sm text-muted">
          Data SEP &amp; rujukan belum tersedia. Jalankan ETL terlebih dahulu.
        </div>
      ) : tab === "keluar" ? (
        <div className="space-y-4">
          <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
            <KpiCard label="Total SEP" value={formatNum(kpi.sep_total)} loading={loading && !data} />
            <KpiCard
              label="Rujukan Keluar"
              value={formatNum(kpi.ruj_total)}
              tone="warn"
              loading={loading && !data}
            />
            <KpiCard
              label="SEP Ralan"
              value={formatNum(kpi.sep_ralan)}
              tone="info"
              loading={loading && !data}
            />
            <KpiCard
              label="SEP Ranap"
              value={formatNum(kpi.sep_ranap)}
              tone="ok"
              loading={loading && !data}
            />
          </div>

          <DataTable
            title="Matriks Penyakit & Faskes Tujuan"
            loading={loading}
            rows={data?.aliran_rows ?? []}
            columns={[
              { key: "kode", label: "ICD-10", mono: true },
              { key: "nama", label: "Diagnosis" },
              { key: "faskes", label: "Faskes Tujuan" },
              { key: "kategori", label: "Kategori" },
              { key: "jumlah", label: "Jumlah", mono: true, align: "right" },
            ]}
          />
        </div>
      ) : tab === "masuk" ? (
        <DataTable
          title="Top FKTP Asal Rujukan Masuk"
          loading={loading}
          rows={data?.pengirim_rows ?? []}
          columns={[
            { key: "faskes", label: "FKTP Asal" },
            { key: "jumlah", label: "Jumlah SEP", mono: true, align: "right" },
            {
              key: "porsi_pct",
              label: "Porsi (%)",
              mono: true,
              align: "right",
              render: (r) => `${r.porsi_pct ?? 0}%`,
            },
          ]}
        />
      ) : tab === "kontrol" ? (
        <DataTable
          title="Kepatuhan Surat Kontrol per Poli"
          loading={loading}
          rows={data?.kontrol_poli_rows ?? []}
          columns={[
            { key: "poli", label: "Poli BPJS" },
            { key: "total", label: "Jatuh Tempo", mono: true, align: "right" },
            { key: "balik", label: "Balik Kontrol", mono: true, align: "right" },
            {
              key: "tidak_balik",
              label: "Tidak Balik",
              mono: true,
              align: "right",
            },
            {
              key: "persen_balik",
              label: "% Kepatuhan",
              mono: true,
              align: "right",
              render: (r) => `${r.persen_balik ?? 0}%`,
            },
          ]}
        />
      ) : (
        <DataTable
          title="Audit Petugas Penerbit SEP"
          loading={loading}
          rows={data?.petugas_rows ?? []}
          columns={[
            { key: "user", label: "User ID", mono: true },
            { key: "nama", label: "Nama Petugas" },
            { key: "cetak", label: "Cetak", mono: true, align: "right" },
            { key: "edit", label: "Edit", mono: true, align: "right" },
            { key: "hapus", label: "Hapus", mono: true, align: "right" },
            {
              key: "rasio_ubah_pct",
              label: "% Edit+Hapus",
              mono: true,
              align: "right",
              render: (r) => `${r.rasio_ubah_pct ?? 0}%`,
            },
          ]}
        />
      )}
    </div>
  );
}
