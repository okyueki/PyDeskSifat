import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { Trash2 } from "lucide-react";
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

type Tab = "ringkasan" | "petugas" | "integritas" | "perbaikan" | "log";

export function PemantauanPage() {
  const init = useMemo(() => defaultRange(7), []);
  const [tab, setTab] = useState<Tab>("ringkasan");
  const [dari, setDari] = useState(init.dari);
  const [sampai, setSampai] = useState(init.sampai);
  const [kategori, setKategori] = useState("tidak_tertib");
  const [cari, setCari] = useState("");
  const [hal, setHal] = useState(1);
  const [data, setData] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [tindakan, setTindakan] = useState("");
  const [pic, setPic] = useState("");
  const [nik, setNik] = useState("");

  const loadData = useCallback(() => {
    const controller = new AbortController();
    const qs = new URLSearchParams({
      tab,
      dari,
      sampai,
      kategori,
      cari,
      hal: String(hal),
    });
    const url = `/api/pemantauan?${qs.toString()}`;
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
  }, [tab, dari, sampai, kategori, cari, hal]);

  useEffect(() => loadData(), [loadData]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!tindakan.trim()) return;
    await apiFetch("/api/pemantauan/tindak-lanjut", {
      method: "POST",
      body: JSON.stringify({ nik, tindakan, pic, kategori }),
    });
    setTindakan("");
    setPic("");
    setNik("");
    loadData();
  };

  const handleDelete = async (id: number) => {
    await apiFetch(`/api/pemantauan/tindak-lanjut/${id}`, { method: "DELETE" });
    loadData();
  };

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="MRMIK 2.2 · AUDIT PENGGUNA"
        title="Audit pengguna"
        subtitle={`Periode ${dari} s/d ${sampai}${
          data?.diperbarui ? ` · Data ditarik ${data.diperbarui}` : ""
        }`}
        csvUrl={`/pemantauan/export/csv?dari=${dari}&sampai=${sampai}&kategori=${kategori}&cari=${encodeURIComponent(cari)}`}
      />

      <TabBar
        active={tab}
        onChange={(k) => {
          setTab(k);
          setHal(1);
        }}
        tabs={[
          { key: "ringkasan", label: "Ringkasan" },
          { key: "petugas", label: "Ranking Petugas" },
          { key: "integritas", label: "Integritas & SoD" },
          { key: "perbaikan", label: "Tindak Lanjut" },
          { key: "log", label: "Log Aktivitas" },
        ]}
      />

      <DateFilterBar
        dari={dari}
        sampai={sampai}
        onDari={setDari}
        onSampai={setSampai}
        extra={
          <>
            <label className="block">
              <span className="mb-1 block text-[10.5px] font-bold uppercase text-muted">
                Kategori
              </span>
              <select
                value={kategori}
                onChange={(e) => {
                  setKategori(e.target.value);
                  setHal(1);
                }}
                className="rounded-lg border border-outline px-2.5 py-1.5 text-xs bg-white"
              >
                {Object.entries(data?.kategori_opsi ?? { tidak_tertib: "Tidak tertib" }).map(
                  ([k, v]) => (
                    <option key={k} value={k}>
                      {String(v)}
                    </option>
                  )
                )}
              </select>
            </label>
            <label className="block">
              <span className="mb-1 block text-[10.5px] font-bold uppercase text-muted">
                Cari NIP / Nama
              </span>
              <input
                type="text"
                value={cari}
                onChange={(e) => setCari(e.target.value)}
                placeholder="Cari..."
                className="rounded-lg border border-outline px-2.5 py-1.5 text-xs"
              />
            </label>
          </>
        }
      />

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {data && !data.siap ? (
        <div className="rounded-2xl border border-outline bg-white p-6 text-sm text-muted">
          Data pemantauan belum tersedia. Jalankan ETL terlebih dahulu.
        </div>
      ) : tab === "ringkasan" ? (
        <div className="space-y-4">
          <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
            <KpiCard label="Total Aktivitas" value={formatNum(data?.total)} loading={loading && !data} />
            <KpiCard
              label="Temuan Fokus"
              value={formatNum(data?.jumlah)}
              sub={`${data?.persen_temuan ?? 0}% dari total`}
              tone="danger"
              loading={loading && !data}
            />
            <KpiCard
              label="Tidak Tertib"
              value={formatNum(data?.jml_tidak_tertib)}
              tone="warn"
              loading={loading && !data}
            />
            <KpiCard
              label="Khusus Dokter"
              value={formatNum(data?.jml_dokter_khusus)}
              tone="info"
              loading={loading && !data}
            />
          </div>

          <DataTable
            title="Top 10 Petugas dengan Temuan"
            loading={loading}
            rows={(data?.rekap ?? []).slice(0, 10)}
            columns={[
              { key: "nik", label: "NIP", mono: true },
              { key: "nama", label: "Nama" },
              { key: "temuan", label: "Temuan", mono: true, align: "right" },
              { key: "skor_risiko", label: "Skor", mono: true, align: "right" },
              { key: "level_risiko", label: "Level" },
            ]}
          />
        </div>
      ) : tab === "petugas" ? (
        <DataTable
          title="Ranking Petugas & Skor Risiko ML"
          loading={loading}
          rows={data?.rekap ?? []}
          columns={[
            { key: "nik", label: "NIP", mono: true },
            { key: "nama", label: "Nama" },
            { key: "skor_risiko", label: "Skor", mono: true, align: "right" },
            { key: "level_risiko", label: "Level" },
            { key: "temuan", label: "Temuan", mono: true, align: "right" },
            { key: "total", label: "Total", mono: true, align: "right" },
            {
              key: "persen",
              label: "%",
              mono: true,
              align: "right",
              render: (r) => `${r.persen ?? 0}%`,
            },
            { key: "aksi_hapus", label: "Hapus", mono: true, align: "right" },
          ]}
        />
      ) : tab === "integritas" ? (
        <div className="space-y-4">
          <DataTable
            title="Audit Tabel Kritis"
            loading={loading}
            rows={data?.tabel_audit ?? []}
            columns={[
              { key: "tabel", label: "Tabel", mono: true },
              { key: "total", label: "Total", mono: true, align: "right" },
              { key: "hapus", label: "Hapus", mono: true, align: "right" },
              { key: "ganti", label: "Ganti", mono: true, align: "right" },
            ]}
          />
          <DataTable
            title="Akun Non-Pegawai"
            loading={loading}
            rows={data?.non_pegawai ?? []}
            columns={[
              { key: "nik", label: "ID Akun", mono: true },
              { key: "jumlah", label: "Aktivitas", mono: true, align: "right" },
            ]}
          />
        </div>
      ) : tab === "perbaikan" ? (
        <div className="space-y-4">
          <form
            onSubmit={handleSubmit}
            className="rounded-2xl border border-outline bg-white p-5 space-y-3"
          >
            <h2 className="text-sm font-bold text-ink">
              Tambah Register Tindak Lanjut
            </h2>
            <div className="grid gap-3 sm:grid-cols-2">
              <input
                type="text"
                value={nik}
                onChange={(e) => setNik(e.target.value)}
                placeholder="NIP (opsional)"
                className="rounded-lg border border-outline px-3 py-2 text-xs font-mono"
              />
              <input
                type="text"
                value={pic}
                onChange={(e) => setPic(e.target.value)}
                placeholder="PIC"
                className="rounded-lg border border-outline px-3 py-2 text-xs"
              />
            </div>
            <textarea
              required
              rows={2}
              value={tindakan}
              onChange={(e) => setTindakan(e.target.value)}
              placeholder="Uraian tindakan perbaikan..."
              className="w-full rounded-lg border border-outline px-3 py-2 text-xs"
            />
            <button
              type="submit"
              className="rounded-xl bg-primary px-4 py-2 text-xs font-semibold text-white hover:bg-primary-soft transition"
            >
              Simpan Tindak Lanjut
            </button>
          </form>

          <DataTable
            title="Daftar Tindak Lanjut"
            loading={loading}
            rows={data?.tindak_lanjut ?? []}
            columns={[
              { key: "nik", label: "NIP", mono: true },
              { key: "tindakan", label: "Tindakan" },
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
      ) : (
        <div className="space-y-3">
          <DataTable
            title="Log Aktivitas Temuan"
            loading={loading}
            rows={data?.rows ?? []}
            columns={[
              { key: "waktu", label: "Waktu", mono: true },
              { key: "nik", label: "NIP", mono: true },
              { key: "nama", label: "Nama" },
              { key: "status", label: "Status" },
              { key: "tabel", label: "Tabel", mono: true },
            ]}
          />
          {data && data.total_hal > 1 && (
            <div className="flex items-center justify-end gap-2 text-xs">
              <button
                disabled={hal <= 1}
                onClick={() => setHal((p) => Math.max(1, p - 1))}
                className="rounded-lg border border-outline bg-white px-3 py-1.5 disabled:opacity-50"
              >
                Sebelumnya
              </button>
              <span className="font-mono text-muted">
                Hal {data.hal} / {data.total_hal}
              </span>
              <button
                disabled={hal >= data.total_hal}
                onClick={() => setHal((p) => p + 1)}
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
