"""Inferensi ML real-time untuk Deteksi Sumbatan (tanpa pandas, murni NumPy)."""
import joblib
import numpy as np
from . import config

_BUNDLE = None


def _load_bundle():
    global _BUNDLE
    if _BUNDLE is None:
        _BUNDLE = joblib.load(config.MODEL_PATH)
    return _BUNDLE


def _slope(y):
    y = np.asarray(y, dtype=float)
    x = np.arange(len(y), dtype=float)
    m = ~np.isnan(y)
    return float(np.polyfit(x[m], y[m], 1)[0]) if m.sum() >= 3 else np.nan


def extract_features(records):
    """
    Menerima list berisi minimal 10 dict data sensor dari Firebase (urut dari lama ke baru).
    Mengembalikan array 2D (1, 14) sesuai urutan FITUR pada metadata.json.
    """
    bundle = _load_bundle()
    window_size = int(bundle.get("panjang_jendela", 10))
    if len(records) < window_size:
        raise ValueError(f"Butuh minimal {window_size} data sensor, baru tersedia {len(records)}")

    w = records[-window_size:]

    hu = np.array([float(r.get("level_up_cm", r.get("level_hulu_cm", np.nan))) for r in w], dtype=float)
    hi = np.array([float(r.get("level_down_cm", r.get("level_hilir_cm", np.nan))) for r in w], dtype=float)
    qi = np.array([float(r.get("flow_up_lpm", r.get("flow_in_lpm", np.nan))) for r in w], dtype=float)
    qo = np.array([float(r.get("flow_down_lpm", r.get("flow_out_lpm", np.nan))) for r in w], dtype=float)

    dL = hu - hi
    qi_mean = float(np.mean(qi))
    qo_mean = float(np.mean(qo))

    fitur_dict = {
        "hulu_mean": float(np.mean(hu)),
        "hilir_mean": float(np.mean(hi)),
        "dL_mean": float(np.mean(dL)),
        "dL_std": float(np.std(dL)),
        "hulu_slope": _slope(hu),
        "hilir_slope": _slope(hi),
        "hulu_std": float(np.std(hu)),
        "hilir_std": float(np.std(hi)),
        "qin_mean": qi_mean,
        "qout_mean": qo_mean,
        "qin_std": float(np.std(qi)),
        "qout_std": float(np.std(qo)),
        "rasio_q": float(qo_mean / qi_mean) if qi_mean > 0 else np.nan,
        "selisih_q": float(qi_mean - qo_mean),
    }

    urutan_fitur = bundle["fitur"]
    X = np.array([[fitur_dict[nama] for nama in urutan_fitur]], dtype=float)
    return X, fitur_dict


def predict_window(records):
    """Melakukan prediksi dari 10 data sensor terakhir."""
    bundle = _load_bundle()
    model = bundle["model"]
    X, fitur_dict = extract_features(records)

    label = str(model.predict(X)[0])
    proba = model.predict_proba(X)[0]
    classes = [str(c) for c in model.classes_]
    prob_map = {cls: round(float(p), 4) for cls, p in zip(classes, proba)}

    return {
        "label": label,
        "confidence": round(float(max(proba)), 4),
        "probabilities": prob_map,
        "features": {k: (None if np.isnan(v) else round(v, 4)) for k, v in fitur_dict.items()},
    }


def status():
    try:
        bundle = _load_bundle()
        return {
            "enabled": True,
            "model_name": bundle.get("nama_model", "unknown"),
            "window_size": bundle.get("panjang_jendela", 10),
            "alarm_consecutive_sec": bundle.get("alarm_detik_beruntun", 5),
            "classes": bundle.get("kelas", []),
        }
    except Exception as e:
        return {"enabled": False, "error": str(e)}