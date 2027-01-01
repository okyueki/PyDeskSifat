export interface ModuleItem {
  name: string;
  data_dir: string;
  url: string;
  title: string;
  kode: string;
  ringkasan: string;
  indikator: string[];
  siap: boolean;
  react_path: string | null;
}

export interface DiabetesRow {
  no_rawat: string;
  no_rkm_medis: string;
  nm_tampil: string;
  jk: string;
  umur: number;
  stts_umur: string;
  aktif: boolean;
  nm_bangsal: string;
  nm_dokter: string;
  tgl_masuk: string | null;
  tgl_keluar: string | null;
  lama: number;
  billing: number;
  biaya_per_hari: number;
  sumber_dm: string;
  icd_dm: string;
  hba1c: number | null;
  hba1c_tgl: string | null;
  hba1c_sumber: string;
  gula: number | null;
  kreatinin: number | null;
  obat_ringkas: string;
  flags: string[];
  skor_prioritas: number;
}

export interface BangsalRow {
  nm_bangsal: string;
  aktif: number;
  episode: number;
  alos: number;
  belum_hba1c: number;
  risiko_tinggi: number;
}

export interface IcdVariasiRow {
  icd: string;
  kasus: number;
  los_min: number;
  los_rata: number;
  los_max: number;
  biaya_min: number;
  biaya_rata: number;
  biaya_max: number;
  biaya_per_hari_rata: number;
  selisih_biaya: number;
  rasio_max_min: number;
}

export interface DiabetesKpi {
  total_billing: number;
  rata_billing: number;
  kasus_billed: number;
  aktif_total: number;
  pulang_total: number;
  semua_total: number;
  aktif_hipo: number;
  aktif_hiper: number;
  aktif_belum_hba1c: number;
  aktif_metformin_ginjal: number;
  aktif_steroid: number;
  aktif_kehamilan: number;
  status_total: number;
  episode_periode: number;
  episode_pulang: number;
  jml_readmisi: number;
  readmisi_pct: number;
  alos_dm: number;
  hba1c_terkontrol: number;
  hba1c_tinggi: number;
  hba1c_kosong: number;
}

export interface DiabetesConfig {
  icd10_diabetes: string[];
  icd10_kehamilan: string[];
  lab_hba1c: string[];
  lab_gula: string[];
  lab_kreatinin: string[];
  lab_egfr: string[];
  obat_insulin: string[];
  obat_metformin: string[];
  obat_oad_lain: string[];
  obat_steroid: string[];
  gula_hipo: number;
  gula_hiper: number;
  hba1c_target: number;
  hba1c_dx: number;
  kreatinin_warn: number;
  etl_days: number;
  readmission_days: number;
  mask_nama: boolean;
}

export interface DiabetesMl {
  tersedia: boolean;
  alasan: string;
  n_sampel: number;
  n_splits?: number;
  target_los: number;
  model_terbaik: string;
  roc_auc_terbaik?: number;
  benchmark: Array<{
    model: string;
    roc_auc: number;
    roc_auc_std: number;
    accuracy_pct: number;
    terpilih: boolean;
  }>;
  fitur_penting: Array<{
    fitur: string;
    skor: number;
    pct: number;
  }>;
  klaster: Array<{
    id: number;
    nama: string;
    jumlah: number;
    porsi_pct: number;
    rata_umur: number;
    rata_lama: number;
    rata_gula: number | null;
    rata_kreatinin: number | null;
    pct_insulin: number;
    pct_steroid: number;
  }>;
}

export interface DiabetesResponse {
  dari: string;
  sampai: string;
  tab: "triage" | "analitik" | "ml" | "config";
  bangsal: string;
  flag: string;
  status: "aktif" | "pulang" | "semua";
  flag_label: Record<string, string>;
  siap: boolean;
  cfg: DiabetesConfig;
  diperbarui?: string;
  kpi?: DiabetesKpi;
  aktif_rows?: DiabetesRow[];
  bangsal_rows?: BangsalRow[];
  icd_variasi_rows?: IcdVariasiRow[];
  bangsal_opsi?: string[];
  ml?: DiabetesMl;
}
