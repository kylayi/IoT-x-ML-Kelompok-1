#!/usr/bin/env python3
"""
src/train.py - melatih model Deteksi Sumbatan dari data/raw dan menyimpannya ke artifacts/.

Tahapan: ambil data -> validasi -> EDA -> jendela 10 s & 14 fitur -> pemisahan per SESI
(latih 01-05, 09, 10 | validasi 06-07 | uji 08) -> Regresi Logistik, Pohon Keputusan, Random Forest
-> bandingkan dengan aturan firmware & aturan dua ambang -> latih ulang model terpilih -> simpan.

Cara pakai (dari folder utama proyek):
  python -m src.train                 # skema B (bawaan)
  python -m src.train --skema A       # label asli: S30-S100 = tersumbat

Laporan & grafik tersimpan di reports/, model di artifacts/model.joblib + artifacts/metadata.json.
"""
import argparse, json, os, sys, warnings
from datetime import datetime

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import joblib
from sklearn.base import clone
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (ConfusionMatrixDisplay, classification_report, confusion_matrix,
                             f1_score, recall_score)
from sklearn.model_selection import GridSearchCV, LeaveOneGroupOut
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier, export_text

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.features import (DIKECUALIKAN, PANJANG_JENDELA, GESER_JENDELA, LEVEL_VALID_CM, FITUR, KELAS,
                          ambil_data, validasi, hitung_fitur, buat_jendela, terapkan_skema, jendela_berjalan)

warnings.filterwarnings("ignore")


def eda(d, out):
    s = d[(d.fase == "stabil") & (d.valid == 1) & (d["mode"] == "AUTO")].copy()
    s["dL"] = s.level_hulu_cm - s.level_hilir_cm
    s["rasio_q"] = s.flow_out_lpm / s.flow_in_lpm.replace(0, np.nan)
    dasar = ["N1", "N2", "A1", "A2", "S30", "S50", "S70", "S100"]
    urut = dasar + sorted(c for c in s.condition_id.dropna().unique() if c not in dasar)   # mis. S100@40, A1@50
    ringkas = s.groupby("condition_id")[["level_hulu_cm", "level_hilir_cm", "dL", "flow_in_lpm", "flow_out_lpm",
                                         "rasio_q"]].agg(["mean", "std"]).round(2).reindex(urut)
    ringkas.to_csv(os.path.join(out, "eda_ringkasan_per_kondisi.csv"))
    per_sesi = s.pivot_table(index="condition_id", columns="sesi", values="dL", aggfunc="mean").round(2).reindex(urut)
    per_sesi.to_csv(os.path.join(out, "eda_selisih_level_per_sesi.csv"))
    jumlah = pd.crosstab(s.condition_id, s.sesi, margins=True)
    jumlah.to_csv(os.path.join(out, "eda_jumlah_baris_stabil.csv"))

    fig, ax = plt.subplots(1, 3, figsize=(15, 4.5))
    data = [s.loc[s.condition_id == c, "dL"].values for c in urut]
    ax[0].boxplot(data, showfliers=False); ax[0].set_xticks(range(1, len(urut) + 1), urut)
    ax[0].axhline(0, color="gray", lw=.8)
    ax[0].set_title("Selisih level hulu - hilir (cm)"); ax[0].set_ylabel("cm")
    for c, w in zip(urut, plt.cm.tab20.colors):
        x = s[s.condition_id == c]
        ax[1].scatter(x.flow_in_lpm, x.level_hulu_cm, s=3, alpha=.3, color=w, label=c)
    ax[1].set_xlabel("Debit masuk (L/menit)"); ax[1].set_ylabel("Level hulu (cm)"); ax[1].legend(markerscale=4, fontsize=7)
    ax[1].set_title("Debit masuk vs level hulu")
    per_sesi.plot(kind="bar", ax=ax[2]); ax[2].axhline(0, color="gray", lw=.8)
    ax[2].set_title("Rata-rata selisih level per sesi"); ax[2].set_ylabel("cm"); ax[2].legend(fontsize=7, title="sesi")
    fig.tight_layout(); fig.savefig(os.path.join(out, "eda_grafik.png"), dpi=130); plt.close(fig)
    return ringkas, per_sesi, jumlah


# ================================ 4. PERSIAPAN: JENDELA & FITUR ================================


def baseline_aturan(f, DL=2.0, RASIO=0.7, LEVEL_BESAR=7.0):
    """Aturan di firmware (diubah ke cm): tersumbat bila dL > 2 cm DAN Qout/Qin < 0.7;
    aliran tinggi bila hulu > 7 cm dan hilir > 5 cm; selain itu normal."""
    sumbat = (f.dL_mean > DL) & (f.rasio_q < RASIO)
    besar = (f.hulu_mean > LEVEL_BESAR) & (f.hilir_mean > LEVEL_BESAR - DL)
    return np.where(sumbat, "tersumbat", np.where(besar, "aliran_tinggi", "normal"))


FITUR_DUA_AMBANG = ["qin_mean", "dL_mean"]


def aturan_dua_ambang():
    """Pembanding kedua yang lebih adil: aturan 'jika-maka' dengan 2 ambang (debit masuk & selisih level)
    yang nilainya DICARI dari data latih (pohon keputusan kedalaman 2). Hanya memakai 2 fitur."""
    return DecisionTreeClassifier(max_depth=2, class_weight="balanced", random_state=0)




def evaluasi_transisi(jb, prediksi, k=3):
    """prediksi: Series label per baris jb. Alarm = k jendela berturut-turut 'tersumbat'.
    Return tabel per kali-jalan dan ringkasan per kondisi."""
    jb = jb.assign(pred=prediksi.values)
    baris = []
    for run, r in jb.groupby("run", sort=False):
        r = r.sort_values("detik")
        sumbat = (r.pred == "tersumbat").astype(int)
        beruntun = sumbat.groupby((sumbat != sumbat.shift()).cumsum()).cumsum()
        alarm = r.detik[beruntun >= k]
        baris.append(dict(sesi=r.sesi.iloc[0], condition_id=r.condition_id.iloc[0],
                          detik_alarm_pertama=alarm.iloc[0] if len(alarm) else np.nan,
                          persen_jendela_tersumbat=round(100 * sumbat.mean(), 1)))
    per_run = pd.DataFrame(baris)
    ring = per_run.groupby("condition_id").agg(
        jumlah_jalan=("sesi", "size"),
        jalan_dengan_alarm=("detik_alarm_pertama", lambda v: int(v.notna().sum())),
        median_detik_alarm=("detik_alarm_pertama", "median"),
        maks_detik_alarm=("detik_alarm_pertama", "max"),
        rata_persen_jendela_tersumbat=("persen_jendela_tersumbat", "mean")).round(1)
    return per_run, ring


# ================================ 6. MODEL ================================
def daftar_model():
    imp = ("isi_kosong", SimpleImputer(strategy="median"))
    return {
        "Regresi Logistik": (Pipeline([imp, ("skala", StandardScaler()),
                                       ("m", LogisticRegression(max_iter=3000, class_weight="balanced"))]),
                             {"m__C": [0.1, 1, 10]}),
        "Pohon Keputusan": (Pipeline([imp, ("m", DecisionTreeClassifier(class_weight="balanced", random_state=0))]),
                            {"m__max_depth": [3, 5, 8], "m__min_samples_leaf": [5, 20]}),
        "Random Forest": (Pipeline([imp, ("m", RandomForestClassifier(n_estimators=300, class_weight="balanced",
                                                                       random_state=0, n_jobs=-1))]),
                          {"m__max_depth": [None, 8], "m__min_samples_leaf": [5, 20]}),
    }


def skor(y, p):
    return dict(f1_makro=round(f1_score(y, p, average="macro"), 3),
                recall_tersumbat=round(recall_score(y, p, labels=["tersumbat"], average="macro", zero_division=0), 3),
                akurasi=round(float((np.asarray(y) == np.asarray(p)).mean()), 3))


def simpan_confusion(y, p, judul, path):
    fig, ax = plt.subplots(figsize=(5, 4.3))
    ConfusionMatrixDisplay(confusion_matrix(y, p, labels=KELAS), display_labels=KELAS).plot(ax=ax, colorbar=False)
    ax.set_title(judul, fontsize=10); plt.xticks(rotation=20); fig.tight_layout(); fig.savefig(path, dpi=130)
    plt.close(fig)


# ================================ UTAMA ================================
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/raw")
    ap.add_argument("--skema", choices=["A", "B"], default="B")
    ap.add_argument("--out", default="reports")
    ap.add_argument("--latih", default="01,02,03,04,05,09,10", help="sesi untuk melatih")
    ap.add_argument("--validasi", default="06,07", help="sesi untuk memilih model & parameter")
    ap.add_argument("--uji", default="08", help="sesi untuk pengujian akhir (hanya dipakai sekali di akhir)")
    a = ap.parse_args()
    a.latih, a.validasi, a.uji = ([x.strip().zfill(2) for x in v.split(",") if x.strip()]
                                  for v in (a.latih, a.validasi, a.uji))
    out = os.path.join(a.out, f"skema_{a.skema}")
    os.makedirs(out, exist_ok=True)
    os.makedirs("data/clean", exist_ok=True)

    print("1. Pengambilan data ...")
    d, log = ambil_data(a.data)
    log.to_csv(os.path.join(out, "1_blok_rekaman.csv"), index=False)
    print(log.to_string(index=False))

    print("\n2. Validasi ...")
    d, dibuang = validasi(d)
    dibuang.to_csv(os.path.join(out, "2_bagian_dikecualikan.csv"), index=False)
    print(dibuang[["file", "baris_dibuang", "alasan"]].to_string(index=False))
    print(f"   baris valid == 0 dari logger: {(d.valid != 1).sum()}  |  di luar {LEVEL_VALID_CM} cm menurut cek ulang: "
          f"{(~d.valid_ulang).sum()}")
    bersih = d[(d.fase == "stabil") & (d.valid == 1) & (d["mode"] == "AUTO")]
    jml = bersih.groupby("session_id").size()
    jml.rename("baris_stabil_valid").to_csv(os.path.join(out, "2_baris_bersih_per_sesi.csv"))
    print("   baris bersih (fase == stabil & valid == 1 & mode == AUTO) per sesi:", jml.to_dict())
    d.drop(columns=["blok"]).to_csv("data/clean/dataset_bersih.csv", index=False)   # data bersih, file terpisah

    print("\n3. EDA ...")
    ringkas, per_sesi, jumlah = eda(d, out)
    print("   rata-rata selisih level hulu-hilir (cm) per kondisi x sesi:"); print(per_sesi.to_string())

    print("\n4. Jendela & fitur ...")
    f_all = buat_jendela(d)
    f, sulit = terapkan_skema(f_all, a.skema)
    f.to_csv(os.path.join(out, "4_fitur.csv"), index=False)
    print(f"   {len(f)} jendela; label: {f.label.value_counts().to_dict()}")

    print("\n5. Pemisahan data per sesi")
    ada = sorted(f.sesi.unique())
    S_LATIH = [x for x in a.latih if x in ada]
    S_VAL = [x for x in a.validasi if x in ada]
    S_UJI = [x for x in a.uji if x in ada]
    for nama_, daftar_, ada_ in (("latih", a.latih, S_LATIH), ("validasi", a.validasi, S_VAL), ("uji", a.uji, S_UJI)):
        hilang = sorted(set(daftar_) - set(ada_))
        print(f"   {nama_:8s}: sesi {', '.join(ada_) or '-'}" + (f"   (belum ada: {', '.join(hilang)})" if hilang else ""))
    lain = sorted(set(ada) - set(S_LATIH) - set(S_VAL) - set(S_UJI))
    if lain:
        print(f"   PERINGATAN: sesi {', '.join(lain)} ada di data tetapi tidak dipakai (atur --latih/--validasi/--uji)")
    latih = f[f.sesi.isin(S_LATIH)]
    val = f[f.sesi.isin(S_VAL)]
    uji = f[f.sesi.isin(S_UJI)]
    logo = LeaveOneGroupOut()
    if not len(val):
        print("   CATATAN: data validasi belum ada -> pemilihan model SEMENTARA memakai validasi silang per sesi "
              "di data latih. Jalankan ulang setelah sesi validasi dikirim.")

    print("\n6-7. Pelatihan & evaluasi ...")
    # ---- daftar metode: nama -> (fungsi pembuat estimator, grid parameter, kolom fitur) ----
    metode = {"Aturan firmware (pembanding 1)": None,
              "Aturan dua ambang (pembanding 2)": (aturan_dua_ambang, {}, FITUR_DUA_AMBANG)}
    for nama_, (pipe_, grid_) in daftar_model().items():
        metode[nama_] = ((lambda p_: (lambda: clone(p_)))(pipe_), grid_, FITUR)

    def latih_dengan(nama_, param_, data_):
        buat_, _, kol_ = metode[nama_]
        return buat_().set_params(**param_).fit(data_[kol_], data_.label)

    def prediksi(nama_, model_, data_):
        if metode[nama_] is None:
            return pd.Series(baseline_aturan(data_), index=data_.index)
        return pd.Series(model_.predict(data_[metode[nama_][2]]), index=data_.index)

    # ---- pilih parameter: latih di sesi latih, nilai di sesi validasi (atau validasi silang bila belum ada) ----
    hasil, param_terbaik = {}, {}
    for nama_, isi_ in metode.items():
        if isi_ is None or not isi_[1]:
            param_terbaik[nama_] = {}
            continue
        buat_, grid_, kol_ = isi_
        if len(val):
            gab = pd.concat([latih, val])
            cv_ = [(np.arange(len(latih)), np.arange(len(latih), len(gab)))]
            gs = GridSearchCV(buat_(), grid_, cv=cv_, scoring="f1_macro", n_jobs=-1).fit(gab[kol_], gab.label)
        else:
            gs = GridSearchCV(buat_(), grid_, cv=logo, scoring="f1_macro", n_jobs=-1).fit(
                latih[kol_], latih.label, groups=latih.sesi.values)
        param_terbaik[nama_] = gs.best_params_

    # ---- skor ----
    baris_tabel, per_sesi = [], {}
    model_latih, model_akhir = {}, {}
    for nama_ in metode:
        par = param_terbaik[nama_]
        # (a) validasi silang per sesi di data latih (diagnostik kestabilan antar sesi)
        p_cv = pd.Series(index=latih.index, dtype=object)
        for tr, te in logo.split(latih, groups=latih.sesi.values):
            m_ = None if metode[nama_] is None else latih_dengan(nama_, par, latih.iloc[tr])
            p_cv.iloc[te] = prediksi(nama_, m_, latih.iloc[te]).values
        f1s = {s_: round(f1_score(latih.label[latih.sesi == s_], p_cv[latih.sesi == s_], average="macro"), 3)
               for s_ in S_LATIH}
        baris = dict(metode=nama_, parameter=str(par), cv_latih_f1=skor(latih.label, p_cv)["f1_makro"],
                     cv_latih_f1_terendah=min(f1s.values()), cv_latih_f1_tertinggi=max(f1s.values()))
        # (b) validasi: dilatih di sesi latih
        model_latih[nama_] = None if metode[nama_] is None else latih_dengan(nama_, par, latih)
        if len(val):
            p_val = prediksi(nama_, model_latih[nama_], val)
            sk = skor(val.label, p_val)
            baris.update(val_f1=sk["f1_makro"], val_recall_tersumbat=sk["recall_tersumbat"])
            for s_ in S_VAL:
                f1s[s_] = round(f1_score(val.label[val.sesi == s_], p_val[val.sesi == s_], average="macro"), 3)
        # (c) uji: dilatih ulang di latih + validasi
        model_akhir[nama_] = None if metode[nama_] is None else latih_dengan(nama_, par, pd.concat([latih, val]))
        if len(uji):
            p_uji = prediksi(nama_, model_akhir[nama_], uji)
            sk = skor(uji.label, p_uji)
            tak = uji.groupby("blk").cumcount() % (PANJANG_JENDELA // GESER_JENDELA) == 0
            baris.update(uji_f1=sk["f1_makro"], uji_recall_tersumbat=sk["recall_tersumbat"], uji_akurasi=sk["akurasi"],
                         uji_f1_tanpa_tumpang_tindih=round(f1_score(uji.label[tak], p_uji[tak], average="macro"), 3))
            for s_ in S_UJI:
                f1s[s_] = round(f1_score(uji.label[uji.sesi == s_], p_uji[uji.sesi == s_], average="macro"), 3)
            simpan_confusion(uji.label, p_uji, f"{nama_} - uji sesi {','.join(S_UJI)}",
                             os.path.join(out, "7_confusion_uji_" + nama_.split(" (")[0].replace(" ", "_").lower() + ".png"))
        per_sesi[nama_] = f1s
        hasil[nama_] = baris
        baris_tabel.append(baris)
    tabel = pd.DataFrame(baris_tabel).set_index("metode")
    tabel.to_csv(os.path.join(out, "7_perbandingan_model.csv"))
    tps = pd.DataFrame(per_sesi).T
    tps.to_csv(os.path.join(out, "7_f1_per_sesi.csv"))
    print(tabel.drop(columns=["parameter"]).to_string())
    print("\n   Skor F1 per sesi (latih: validasi silang | validasi: model dari sesi latih | uji: model dari latih+validasi):")
    print(tps.to_string())

    # ---- pilih model ML: dari VALIDASI (atau validasi silang bila validasi belum ada), BUKAN dari uji ----
    kriteria = "val_f1" if len(val) else "cv_latih_f1"
    kandidat = [n for n in metode if metode[n] is not None and "Aturan" not in n]
    terbaik = max(kandidat, key=lambda n: hasil[n][kriteria])
    print(f"\n   Model terpilih berdasarkan {kriteria}: {terbaik}  parameter {param_terbaik[terbaik]}")
    with open(os.path.join(out, "7_laporan_klasifikasi.txt"), "w", encoding="utf-8") as fh:
        fh.write(f"Model terpilih: {terbaik} (dipilih dari {kriteria})\nParameter: {param_terbaik[terbaik]}\n")
        fh.write(f"Sesi latih {S_LATIH} | validasi {S_VAL} | uji {S_UJI}\n")
        for judul_, data_, mdl_ in (("VALIDASI", val, model_latih[terbaik]), ("UJI", uji, model_akhir[terbaik])):
            if len(data_):
                pr = prediksi(terbaik, mdl_, data_)
                lap = classification_report(data_.label, pr, labels=KELAS, zero_division=0)
                fh.write(f"\n===== {judul_} =====\n{lap}\nPer kondisi:\n{pd.crosstab(data_.condition_id, pr).to_string()}\n")
                print(f"   {judul_}:\n{lap}")
        fh.write("\nAturan dua ambang (pembanding 2) yang dipelajari dari latih+validasi:\n")
        fh.write(export_text(model_akhir["Aturan dua ambang (pembanding 2)"], feature_names=FITUR_DUA_AMBANG))

    if len(sulit):                                               # bagaimana model memperlakukan S30-S70
        tab = pd.crosstab(sulit.condition_id, prediksi(terbaik, model_akhir[terbaik], sulit))
        tab.to_csv(os.path.join(out, "7_prediksi_kondisi_S30_S70.csv"))
        print("   Prediksi model untuk S30-S70 (tidak dipakai melatih):"); print(tab.to_string())

    print("\n7b. Uji saat kondisi berubah (termasuk fase transisi) ...")
    # tiap sesi diprediksi oleh model yang TIDAK pernah melihat sesi itu
    jb = jendela_berjalan(d)
    if a.skema == "B":
        jb = jb[~jb.condition_id.isin(["S30", "S50", "S70"])]
    jb = jb[jb.sesi.isin(S_LATIH + S_VAL + S_UJI)]
    ringkas_transisi = {}
    for nama_ in ["Aturan dua ambang (pembanding 2)", terbaik]:
        pred = pd.Series(index=jb.index, dtype=object)
        for s_ in sorted(jb.sesi.unique()):
            if s_ in S_UJI:
                m_ = model_akhir[nama_]
            elif s_ in S_VAL:
                m_ = model_latih[nama_]
            else:
                m_ = latih_dengan(nama_, param_terbaik[nama_], latih[latih.sesi != s_])
            X_ = jb[jb.sesi == s_]
            pred[X_.index] = prediksi(nama_, m_, X_).values
        tag = "dua_ambang" if "ambang" in nama_ else "model_terpilih"
        for k_ in (3, 5, 10):            # alarm baru dinyalakan setelah k jendela (detik) berturut-turut 'tersumbat'
            per_run, ring = evaluasi_transisi(jb, pred, k=k_)
            per_run.to_csv(os.path.join(out, f"7b_transisi_per_jalan_{tag}_k{k_}.csv"), index=False)
            ring.to_csv(os.path.join(out, f"7b_transisi_ringkas_{tag}_k{k_}.csv"))
            ringkas_transisi[f"{nama_} | k={k_}"] = ring
            print(f"   {nama_}: alarm = {k_} jendela berturut-turut 'tersumbat'")
            print(ring[["jumlah_jalan", "jalan_dengan_alarm", "median_detik_alarm", "maks_detik_alarm"]].to_string())

    print("\n8. Model akhir = model terpilih dilatih dengan sesi latih + validasi")
    final = model_akhir[terbaik]
    if hasattr(final[-1], "feature_importances_"):
        imp = pd.Series(final[-1].feature_importances_, index=FITUR).sort_values()
        fig, ax = plt.subplots(figsize=(6, 4.5)); imp.plot.barh(ax=ax); ax.set_title(f"Kepentingan fitur - {terbaik}")
        fig.tight_layout(); fig.savefig(os.path.join(out, "8_kepentingan_fitur.png"), dpi=130); plt.close(fig)

    print("9. Simpan model ...")
    paket = dict(model=final, fitur=FITUR, kelas=sorted(f.label.unique()), skema=a.skema,
                 panjang_jendela=PANJANG_JENDELA, alarm_detik_beruntun=5, nama_model=terbaik,
                 parameter=param_terbaik[terbaik], dibuat=datetime.now().isoformat(), satuan_level="cm",
                 sesi_latih=S_LATIH, sesi_validasi=S_VAL, sesi_uji=S_UJI)
    joblib.dump(paket, os.path.join(out, "model_sumbatan.joblib"))
    os.makedirs("artifacts", exist_ok=True)
    joblib.dump(paket, os.path.join("artifacts", "model.joblib"))          # dipakai app/api_backend/inference.py
    meta = {k_: v_ for k_, v_ in paket.items() if k_ != "model"}
    with open(os.path.join("artifacts", "metadata.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2, ensure_ascii=False, default=str)
    with open(os.path.join(out, "ringkasan.json"), "w", encoding="utf-8") as fh:
        json.dump(dict(skema=a.skema, sesi=dict(latih=S_LATIH, validasi=S_VAL, uji=S_UJI),
                       model_terpilih=terbaik, kriteria_pemilihan=kriteria, hasil=hasil, f1_per_sesi=per_sesi,
                       uji_transisi={k_: v_.to_dict() for k_, v_ in ringkas_transisi.items()},
                       jumlah_jendela={k_: v_.label.value_counts().to_dict() for k_, v_ in
                                       (("latih", latih), ("validasi", val), ("uji", uji))}),
                  fh, indent=2, ensure_ascii=False, default=str)
    print(f"\nSelesai. Semua hasil ada di {out}/ dan data bersih di data/clean/dataset_bersih.csv")


if __name__ == "__main__":
    main()