"""
src/features.py - pembacaan data, validasi, dan ekstraksi fitur untuk Deteksi Sumbatan.

Dipakai oleh DUA program agar fitur dihitung dengan cara yang SAMA:
  * src/train.py                  (melatih model)
  * app/api_backend/inference.py  (prediksi waktu nyata dari MQTT)
"""
import csv, glob, os, warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

# ================================ PENGATURAN ================================
# ================================ PENGATURAN ================================
# Bagian rekaman yang TIDAK dipakai (data mentah tetap utuh di data/raw). Alasan wajib ditulis di laporan.
DIKECUALIKAN = [
    # (file, waktu mulai, waktu selesai, alasan)
    ("sesi_02.csv", "2026-12-01 00:00", "2026-12-02 00:00",
     "uji coba N2 10 menit tanggal 1 Des, protokol berbeda (transisi 60 s, rekam 540 s), tergabung karena bentrok git"),
    ("sesi_05.csv", "2026-12-04 00:00", "2026-12-04 14:35:12",
     "percobaan awal sesi 05: dua program perekam berjalan bersamaan (baris ganda & rusak), lalu dihentikan"),
]
PANJANG_JENDELA = 10       # detik (1 baris = 1 detik)
GESER_JENDELA = 2          # detik
LEVEL_VALID_CM = (0.0, 12.0)

FITUR = ["hulu_mean", "hilir_mean", "dL_mean", "dL_std", "hulu_slope", "hilir_slope", "hulu_std", "hilir_std",
         "qin_mean", "qout_mean", "qin_std", "qout_std", "rasio_q", "selisih_q"]
# Catatan: pump_pct dan gate_pct SENGAJA tidak dipakai sebagai fitur. gate_pct = posisi sumbatan (sama dengan
# label -> bocor), dan di dunia nyata posisi sumbatan tidak diketahui.

KELAS = ["normal", "aliran_tinggi", "tersumbat"]
KOLOM_TERLARANG = {"gate_pct", "pump_pct", "tingkat_sumbatan_pct", "condition_id", "label", "run_ke"}
assert not KOLOM_TERLARANG & set(FITUR), "kolom pengaturan aktuator/label tidak boleh menjadi fitur"


# ================================ PENGAMBILAN & VALIDASI DATA ================================
def baca_blok(path):
    """Pecah file menjadi blok rekaman. Tanda bentrok git (<<<<<<< ======= >>>>>>>) memisahkan blok."""
    blok, cur = [], []
    for line in open(path, encoding="utf-8").read().splitlines():
        if line.startswith(("<<<<<<<", "=======", ">>>>>>>")):
            if cur:
                blok.append(cur)
            cur = []
            continue
        cur.append(line)
    if cur:
        blok.append(cur)
    hasil = []
    for b in blok:
        hdr = next(csv.reader([b[0]]))
        rows, rusak = [], 0
        for line in b[1:]:
            r = next(csv.reader([line])) if line else []
            if len(r) == len(hdr) and r[0][:2] == "20":
                rows.append(r)
            else:
                rusak += 1
        hasil.append((pd.DataFrame(rows, columns=hdr), rusak))
    return hasil


def ambil_data(folder):
    semua, log = [], []
    for f in sorted(glob.glob(os.path.join(folder, "sesi_*.csv"))):
        if f.endswith("_events.csv"):
            continue
        for i, (df, rusak) in enumerate(baca_blok(f)):
            satuan = "mm" if "level_hulu_mm" in df else "cm"
            for pos in ("hulu", "hilir"):                       # samakan satuan level ke cm
                if f"level_{pos}_mm" in df:
                    df[f"level_{pos}_cm"] = pd.to_numeric(df.pop(f"level_{pos}_mm"), errors="coerce") / 10
            for c in ["level_hulu_cm", "level_hilir_cm", "flow_in_lpm", "flow_out_lpm", "pump_pct", "gate_pct",
                      "uptime_s", "valid", "tingkat_sumbatan_pct"]:
                df[c] = pd.to_numeric(df[c], errors="coerce")
            df["timestamp"] = pd.to_datetime(df["timestamp"])
            n0 = len(df)
            df = df.drop_duplicates(subset=["uptime_s"])         # pesan yang sama ditulis dua kali
            df["file"], df["blok"] = os.path.basename(f), i
            df["sesi"] = df["session_id"].str.lstrip("S").str.zfill(2)    # pengelompokan berdasarkan session_id
            log.append(dict(file=os.path.basename(f), blok=i, satuan_asal=satuan, mulai=df.timestamp.min(),
                            selesai=df.timestamp.max(), baris=n0, rusak=rusak, ganda=n0 - len(df)))
            semua.append(df)
    return pd.concat(semua, ignore_index=True), pd.DataFrame(log)


# ================================ 2. VALIDASI ================================
def validasi(d):
    catatan = []
    for f, t0, t1, alasan in DIKECUALIKAN:
        m = (d.file == f) & (d.timestamp >= t0) & (d.timestamp < t1)
        catatan.append(dict(file=f, dari=t0, sampai=t1, baris_dibuang=int(m.sum()), alasan=alasan))
        d = d[~m]
    lv = d[["level_hulu_cm", "level_hilir_cm"]]
    d = d.assign(valid_ulang=(lv.ge(LEVEL_VALID_CM[0]) & lv.le(LEVEL_VALID_CM[1])).all(axis=1)
                 & d.flow_in_lpm.notna() & d.flow_out_lpm.notna())
    return d, pd.DataFrame(catatan)




# ================================ FITUR JENDELA 10 DETIK ================================
def _slope(y):
    y = np.asarray(y, float); x = np.arange(len(y)); m = ~np.isnan(y)
    return np.polyfit(x[m], y[m], 1)[0] if m.sum() >= 3 else np.nan


def hitung_fitur(w):
    """w: DataFrame berisi PANJANG_JENDELA baris berurutan. Dipakai juga oleh program inferensi."""
    hu, hi = w.level_hulu_cm.values.astype(float), w.level_hilir_cm.values.astype(float)
    qi, qo = w.flow_in_lpm.values.astype(float), w.flow_out_lpm.values.astype(float)
    return dict(hulu_mean=hu.mean(), hilir_mean=hi.mean(), dL_mean=(hu - hi).mean(), dL_std=(hu - hi).std(),
                hulu_slope=_slope(hu), hilir_slope=_slope(hi), hulu_std=hu.std(), hilir_std=hi.std(),
                qin_mean=qi.mean(), qout_mean=qo.mean(), qin_std=qi.std(), qout_std=qo.std(),
                rasio_q=qo.mean() / qi.mean() if qi.mean() > 0 else np.nan, selisih_q=qi.mean() - qo.mean())


def buat_jendela(d):
    s = d[(d.fase == "stabil") & (d.valid == 1) & (d["mode"] == "AUTO")].sort_values("timestamp").copy()
    # blok = satu kali kondisi dijalankan; jendela tidak boleh melintasi dua kondisi
    s["blk"] = (s.condition_id != s.condition_id.shift()).cumsum()
    out = []
    for (sesi, blk), x in s.groupby(["sesi", "blk"], sort=False):
        for i in range(0, len(x) - PANJANG_JENDELA + 1, GESER_JENDELA):
            w = x.iloc[i:i + PANJANG_JENDELA]
            if (w.timestamp.iloc[-1] - w.timestamp.iloc[0]).total_seconds() > PANJANG_JENDELA + 3:
                continue                                         # ada data hilang di tengah jendela
            out.append(dict(sesi=sesi, blk=f"{sesi}_{blk}", condition_id=w.condition_id.iloc[0],
                            label_asli=w.label.iloc[0], **hitung_fitur(w)))
    return pd.DataFrame(out)


def terapkan_skema(f, skema):
    f = f.copy()
    if skema == "B":
        # tersumbat = S100 saja; S30-S70 tidak dipakai karena sensor tidak menunjukkan efek sumbatan
        # (selisih level hulu-hilir sama dengan kondisi normal). Disimpan terpisah untuk dibahas.
        sulit = f[f.condition_id.isin(["S30", "S50", "S70"])].copy()
        f = f[~f.condition_id.isin(["S30", "S50", "S70"])]
    else:
        sulit = f.iloc[0:0].copy()
    f["label"] = f.label_asli
    return f, sulit




def jendela_berjalan(d):
    """Simulasi pemakaian nyata: sejak kondisi dimulai (termasuk fase transisi), tiap detik dibuat satu jendela
    10 detik dan diprediksi. Dipakai untuk mengukur waktu deteksi & salah alarm."""
    x = d[d.fase.isin(["transisi", "stabil"]) & (d.valid == 1) & (d["mode"] == "AUTO") & d.condition_id.fillna("").ne("")]
    x = x.sort_values("timestamp").copy()
    kunci_run = x.sesi + "|" + x.condition_id + "|" + x.run_ke.astype(str)
    x["run"] = (kunci_run != kunci_run.shift()).cumsum()
    out = []
    for run, r in x.groupby("run", sort=False):
        t0 = r.timestamp.iloc[0]
        for i in range(0, len(r) - PANJANG_JENDELA + 1):
            w = r.iloc[i:i + PANJANG_JENDELA]
            if (w.timestamp.iloc[-1] - w.timestamp.iloc[0]).total_seconds() > PANJANG_JENDELA + 3:
                continue
            out.append(dict(sesi=w.sesi.iloc[0], run=run, condition_id=w.condition_id.iloc[0],
                            fase=w.fase.iloc[-1], detik=(w.timestamp.iloc[-1] - t0).total_seconds(),
                            **hitung_fitur(w)))
    return pd.DataFrame(out)


