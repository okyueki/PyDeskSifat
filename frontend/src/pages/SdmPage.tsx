import { useEffect, useMemo, useState } from "react";
import { apiCachePeek, apiFetch } from "../api";
import {
  DataTable,
  DateFilterBar,
  KpiCard,
  PageHeader,
  TabBar,
  defaultRange,
  formatRp,
} from "../components/Ui";

type Tab = "dokter" | "pegawai" | "bangsal" | "unit";

export function SdmPage() {
  const init = useMemo(() => defaultRange(30), []);
  const [tab, setTab] = useState<Tab>("dokter");
  const [dari, setDari] = useState(init.dari);
  const [sampai, setSampai] = useState(init.sampai);
  const [data, setData] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    const qs = new URLSearchParams({ tab, dari, sampai });
    const url = `/api/sdm?${qs.toString()}`;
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

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="SDM & KAPASITAS"
        title="SDM dan kapasitas"
        subtitle={`Periode ${dari} s/d ${sampai}${
          data?.diperbarui ? ` · Data ditarik ${data.diperbarui}` : ""
        }`}
        csvUrl={`/sdm/export/csv?tab=${tab === "dokter" ? "dokter" : "pegawai"}&dari=${dari}&sampai=${sampai}`}
      />

      <TabBar
        active={tab}
        onChange={setTab}
        tabs={[
          { key: "dokter", label: "Beban Dokter" },
          { key: "pegawai", label: "Kepatuhan Pegawai" },
          { key: "bangsal", label: "BOR & Bangsal" },
          { key: "unit", label: "Rekap Unit" },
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
        <KpiCard
          label="BOR RS"
          value={`${data?.bor_rs ?? 0}%`}
          sub={`${data?.total_tt ?? 0} tempat tidur`}
          tone="info"
          loading={loading && !data}
        />
        <KpiCard
          label="Pegawai Tidak Tertib"
          value={data?.jml_peg_tidak_tertib ?? 0}
          tone="danger"
          loading={loading && !data}
        />
        <KpiCard
          label="Aktivitas Khusus Dokter"
          value={data?.jml_dr_khusus ?? 0}
          tone="warn"
          loading={loading && !data}
        />
        <KpiCard
          label="Jadwal Belum Lengkap"
          value={data?.jml_jadwal_kosong ?? 0}
          loading={loading && !data}
        />
      </div>

      {data && !data.siap ? (
        <div className="rounded-2xl border border-outline bg-white p-6 text-sm text-muted">
          Data SDM/pemantauan belum tersedia. Jalankan ETL terlebih dahulu.
        </div>
      ) : tab === "dokter" ? (
        <DataTable
          title="Beban Pasien per Dokter"
          loading={loading}
          rows={data?.dokter_rows ?? []}
          columns={[
            { key: "nm_dokter", label: "Dokter" },
            { key: "poli_utama", label: "Poli Utama" },
            { key: "kunjungan", label: "Pasien", mono: true, align: "right" },
            { key: "rata_harian", label: "Rata/Hr", mono: true, align: "right" },
            {
              key: "aktivitas_simrs",
              label: "Log SIMRS",
              mono: true,
              align: "right",
            },
            {
              key: "billing",
              label: "Billing",
              mono: true,
              align: "right",
              render: (r) => formatRp(Number(r.billing ?? 0)),
            },
          ]}
        />
      ) : tab === "pegawai" ? (
        <DataTable
          title="Kepatuhan Jadwal Shift Pegawai"
          loading={loading}
          rows={data?.pegawai_rekap ?? []}
          columns={[
            { key: "nik", label: "NIP", mono: true },
            { key: "nama", label: "Nama" },
            { key: "temuan", label: "Temuan", mono: true, align: "right" },
            { key: "total", label: "Total", mono: true, align: "right" },
            {
              key: "persen",
              label: "Rasio",
              mono: true,
              align: "right",
              render: (r) => `${r.persen ?? 0}%`,
            },
            { key: "status_utama", label: "Status Dominan" },
          ]}
        />
      ) : tab === "bangsal" ? (
        <DataTable
          title="Kapasitas & BOR per Bangsal"
          loading={loading}
          rows={data?.bangsal_rows ?? []}
          columns={[
            { key: "nm_bangsal", label: "Bangsal" },
            { key: "tt", label: "TT", mono: true, align: "right" },
            { key: "pasien", label: "Pasien", mono: true, align: "right" },
            {
              key: "bor",
              label: "BOR",
              mono: true,
              align: "right",
              render: (r) => `${r.bor ?? 0}%`,
            },
            { key: "alos", label: "ALOS (hr)", mono: true, align: "right" },
          ]}
        />
      ) : (
        <DataTable
          title="Rekap Kepatuhan per Unit"
          loading={loading}
          rows={data?.unit_rows ?? []}
          columns={[
            { key: "unit", label: "Unit / Departemen" },
            { key: "pegawai", label: "Pegawai", mono: true, align: "right" },
            { key: "temuan", label: "Temuan", mono: true, align: "right" },
            { key: "total", label: "Aktivitas", mono: true, align: "right" },
            {
              key: "persen",
              label: "% Temuan",
              mono: true,
              align: "right",
              render: (r) => `${r.persen ?? 0}%`,
            },
          ]}
        />
      )}
    </div>
  );
}
