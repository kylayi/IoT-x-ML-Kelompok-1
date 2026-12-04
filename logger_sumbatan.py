#!/usr/bin/env python3
"""
logger_sumbatan.py - perekam dataset primer Deteksi Sumbatan (Topik 1 UAS IoTxML)

Alur: ESP32 --MQTT (broker.emqx.io)--> script ini --> data/raw/sesi_XX.csv
Script juga mengatur pompa & pintu lewat API web ESP32 (http://<IP>/api/cmd),
sehingga label selalu cocok dengan kondisi fisik yang benar-benar dipasang.

Install sekali:   pip install paho-mqtt
Jalankan:         python logger_sumbatan.py --sesi 01 --host 192.168.1.23
                  (IP ESP32 lihat di Serial Monitor: "[WIFI] IP: ...")

Laptop & ESP32 harus di Wi-Fi yang sama (untuk API web) dan laptop harus online (untuk MQTT).
"""
import argparse, csv, json, os, random, sys, threading, time
import urllib.parse, urllib.request
from datetime import datetime

try:
    import paho.mqtt.client as mqtt
except ImportError:
    sys.exit("Library belum ada. Jalankan dulu:  pip install paho-mqtt")

# ============================ PENGATURAN (ISI DARI KALIBRASI) ============================
BROKER, PORT = "broker.emqx.io", 1883

# Duty pompa (%) -> isi setelah kalibrasi (perintah p <angka> di menu).
# rendah: Qin ~1.2-1.5 L/min | sedang: ~2 L/min | tinggi/maks: setinggi mungkin, level < 10 cm saat pintu 100%
POMPA_PCT = {"rendah": 30, "sedang": 40, "tinggi": 45, "maks": 55}

# ID: (label, level pompa, bukaan pintu %)
# Tingkat sumbatan = 100 - bukaan pintu. S100 = tertutup maksimal.
KONDISI = {
    "N1":   ("normal",        "rendah", 100),
    "N2":   ("normal",        "sedang", 100),
    "A1":   ("aliran_tinggi", "tinggi", 100),
    "A2":   ("aliran_tinggi", "maks",   100),
    "S30":  ("tersumbat",     "sedang",  70),   # sumbatan 30 %
    "S50":  ("tersumbat",     "sedang",  50),   # sumbatan 50 %
    "S70":  ("tersumbat",     "sedang",  30),   # sumbatan 70 %
    "S100": ("tersumbat",     "rendah",   0),   # sumbatan maksimal (tertutup total); pompa rendah agar tidak cepat luap
}
KONDISI_TRAINING = ["N1", "N2", "A1", "A2", "S30", "S50", "S70", "S100"]
DATA_BASI_S = 5        # telemetri tidak datang > 5 s -> dianggap putus
LEVEL_VALID = (0, 12) # cm, rentang valid ultrasonik (tinggi akuarium)

KOLOM = ["timestamp", "session_id", "operator", "device_id", "run_ke", "condition_id", "label", "tingkat_sumbatan_pct", "fase",
         "level_hulu_cm", "level_hilir_cm", "flow_in_lpm", "flow_out_lpm", "liter_in", "liter_out",
         "pump_pct", "gate_pct", "mode", "kondisi_fw", "ambil_data", "wifi_rssi", "uptime_s", "valid", "notes"]

# ============================ STATUS BERSAMA ============================
kunci = threading.Lock()
st = {"cid": "", "label": "", "fase": "idle", "run": 0, "notes": "",
      "last": None, "t_last": 0.0, "device": None, "n_baris": 0}


def ts():
    return datetime.now().isoformat(timespec="milliseconds")


class Perekam:
    def __init__(self, path_data, path_event, sesi, operator):
        baru = not os.path.exists(path_data)
        self.f = open(path_data, "a", newline="", encoding="utf-8")   # append: data mentah tidak ditimpa
        self.w = csv.DictWriter(self.f, fieldnames=KOLOM)
        if baru:
            self.w.writeheader()
        baru_e = not os.path.exists(path_event)
        self.fe = open(path_event, "a", newline="", encoding="utf-8")
        self.we = csv.writer(self.fe)
        if baru_e:
            self.we.writerow(["timestamp", "session_id", "event"])
        self.sesi, self.operator = sesi, operator

    def baris(self, row):
        self.w.writerow(row); self.f.flush()

    def event(self, teks):
        self.we.writerow([ts(), self.sesi, teks]); self.fe.flush()
        print(f"\n  [EVENT] {teks}")


def cek_valid(d):
    for k in ("level_hulu_cm", "level_hilir_cm"):
        v = d.get(k)
        if v is None or not (LEVEL_VALID[0] <= v <= LEVEL_VALID[1]):
            return 0
    return int(d.get("flow_in_lpm") is not None and d.get("flow_out_lpm") is not None)


# ============================ MQTT ============================
# Nama kolom telemetri bisa berbeda antar versi firmware / API web -> disamakan di sini.
ALIAS = {
    "level_hulu_mm":  ("level_hulu_mm", "level_hulu", "hulu_mm", "hulu"),
    "level_hilir_mm": ("level_hilir_mm", "level_hilir", "hilir_mm", "hilir"),
    "flow_in_lpm":    ("flow_in_lpm", "q_in", "qin", "flow_in"),
    "flow_out_lpm":   ("flow_out_lpm", "q_out", "qout", "flow_out"),
    "pump_pct":       ("pump_pct", "pompa_pct"),
    "gate_pct":       ("gate_pct", "pintu_pct"),
    "wifi_rssi":      ("wifi_rssi", "rssi"),
}
KOLOM_TIDAK_DIKENAL = set()


def samakan_kolom(d):
    # firmware baru mengirim level dalam cm -> ubah ke mm agar dataset tetap satu satuan
    for posisi in ("hulu", "hilir"):
        mm, cm = f"level_{posisi}_mm", f"level_{posisi}_cm"
        if d.get(mm) is None and d.get(cm) is not None:
            try:
                d[mm] = round(float(str(d[cm]).replace(",", ".")) * 10.0, 1)
                d["satuan_level_asal"] = "cm"
            except ValueError:
                d[mm] = None
    for baku, nama_lain in ALIAS.items():
        if d.get(baku) is None:
            for n in nama_lain:
                if d.get(n) is not None:
                    d[baku] = d[n]
                    break
    for k in ("level_hulu_mm", "level_hilir_mm", "flow_in_lpm", "flow_out_lpm"):
        v = d.get(k)
        if isinstance(v, str):                       # angka terkirim sebagai teks
            try:
                d[k] = float(v.replace(",", "."))
            except ValueError:
                d[k] = None
    return d


def buat_mqtt(rek, device_filter):
    topik = f"iotxml/sumbatan/{device_filter or '+'}/telemetry"

    def on_connect(client, userdata, *args):
        print(f"[MQTT] tersambung ke {BROKER}, subscribe {topik}")
        client.subscribe(topik)

    def on_message(client, userdata, msg):
        dev = msg.topic.split("/")[2]
        try:
            d = samakan_kolom(json.loads(msg.payload.decode()))
        except Exception:
            print(f"\n[MQTT] pesan tidak bisa dibaca: {msg.payload[:120]!r}")
            return
        if d.get("level_hulu_mm") is None and "level" not in KOLOM_TIDAK_DIKENAL:
            KOLOM_TIDAK_DIKENAL.add("level")
            print(f"\n[MQTT] PERINGATAN: level hulu tidak ada / null di telemetri. Kolom diterima: {sorted(d)}")
        with kunci:
            if st["device"] is None:
                st["device"] = dev
                print(f"\n[MQTT] perangkat terkunci: {dev}  (pakai --device {dev} agar pasti)")
            if dev != st["device"]:
                return                          # abaikan perangkat kelompok lain di broker publik
            st["last"], st["t_last"] = d, time.time()
            fase = st["fase"]
            label = st["label"] if fase == "stabil" else ("transisi" if fase == "transisi" else "")
            row = {
                "timestamp": ts(), "session_id": rek.sesi, "operator": rek.operator, "device_id": dev,
                "run_ke": st["run"] if st["cid"] else "", "condition_id": st["cid"], "label": label,
                "tingkat_sumbatan_pct": (100 - KONDISI[st["cid"]][2]) if st["cid"] in KONDISI else "", "fase": fase,
                "level_hulu_cm": d.get("level_hulu_cm"), "level_hilir_cm": d.get("level_hilir_cm"),
                "flow_in_lpm": d.get("flow_in_lpm"), "flow_out_lpm": d.get("flow_out_lpm"),
                "liter_in": d.get("liter_in"), "liter_out": d.get("liter_out"),
                "pump_pct": d.get("pump_pct"), "gate_pct": d.get("gate_pct"),
                "mode": d.get("mode"), "kondisi_fw": d.get("kondisi"), "ambil_data": d.get("ambil_data"),
                "wifi_rssi": d.get("wifi_rssi"), "uptime_s": d.get("uptime_s"),
                "valid": cek_valid(d), "notes": st["notes"],
            }
            rek.baris(row)
            st["n_baris"] += 1

    cid = f"logger_{random.randint(0, 0xFFFFFF):06X}"
    try:
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cid)   # paho-mqtt 2.x
    except AttributeError:
        c = mqtt.Client(client_id=cid)                                     # paho-mqtt 1.x
    c.on_connect, c.on_message = on_connect, on_message
    c.reconnect_delay_set(1, 10)
    c.connect_async(BROKER, PORT, keepalive=30)
    c.loop_start()
    return c


# ============================ API WEB ESP32 ============================
HOST = None

def kirim(perintah):
    if not HOST:
        return None
    url = f"http://{HOST}/api/cmd?c={urllib.parse.quote(perintah)}"
    try:
        with urllib.request.urlopen(url, timeout=3) as r:
            return r.read().decode()
    except Exception as e:
        print(f"\n  [HTTP] gagal kirim '{perintah}' ke {HOST}: {e}")
        return None


def data_terakhir():
    with kunci:
        return st["last"], time.time() - st["t_last"] if st["t_last"] else 1e9


def pastikan_auto(rek, batas_s=180):
    """Bawa ESP32 ke mode AUTO (reset -> start). Tunggu bila level masih tinggi."""
    if HOST and kirim("data=1") is None:
        print(f"\n  !! ESP32 tidak bisa dihubungi di http://{HOST}. Cek IP di Serial Monitor,"
              f"\n     pastikan laptop di Wi-Fi yang sama, dan coba buka alamat itu di browser.")
        return False
    t0 = time.time()
    while time.time() - t0 < batas_s:
        d, umur = data_terakhir()
        if d and umur < DATA_BASI_S and d.get("mode") == "AUTO":
            return True
        kirim("gate=100"); kirim("reset"); kirim("start")
        print(f"\r  menunggu mode AUTO (mode sekarang: {d.get('mode') if d else '?'}) ...", end="", flush=True)
        time.sleep(3)
    rek.event("GAGAL masuk mode AUTO")
    return False


def atur_kondisi(cid):
    label, pompa, pintu = KONDISI[cid]
    pct = POMPA_PCT[pompa]
    ok1, ok2 = kirim(f"pump={pct}"), kirim(f"gate={pintu}")
    if ok1 is None or ok2 is None:
        input(f"\n  >> ATUR MANUAL di dashboard: pompa {pct}%, pintu {pintu}%  lalu tekan Enter ")


def tampil(prefix, sisa):
    d, umur = data_terakhir()
    if d is None or umur > DATA_BASI_S:
        info = "!! DATA PUTUS / BELUM ADA TELEMETRI !!"
    else:
        f = lambda v, n=1: "  -  " if v is None else f"{v:5.{n}f}"
        info = (f"hulu {f(d.get('level_hulu_cm'))} hilir {f(d.get('level_hilir_cm'))} cm | "
                f"Qin {f(d.get('flow_in_lpm'),2)} Qout {f(d.get('flow_out_lpm'),2)} | "
                f"pompa {d.get('pump_pct')}% pintu {d.get('gate_pct')}% | {d.get('mode')}")
    print(f"\r  {prefix} sisa {sisa:3d}s | {info}   ", end="", flush=True)


def _jalani_fase(cid, t_trans, t_stabil):
    """Jalankan transisi lalu rekam stabil.
    Return (status, sisa_stabil_s, data): status 'ok', 'alarm' (interlock luap) atau 'stop'."""
    for fase, durasi in (("transisi", t_trans), ("stabil", t_stabil)):
        with kunci:
            st["fase"] = fase
        t_akhir = time.time() + durasi
        while time.time() < t_akhir:
            d, umur = data_terakhir()
            if d and umur < DATA_BASI_S and d.get("mode") in ("ALARM", "STOP"):
                sisa = t_stabil if fase == "transisi" else max(0, int(t_akhir - time.time()))
                return ("alarm" if d.get("mode") == "ALARM" else "stop"), sisa, d
            tampil(f"[{fase:8s}] {cid}", int(t_akhir - time.time()))
            time.sleep(0.5)
    return "ok", 0, None


<<<<<<< HEAD
def tunggu_level_turun(rek, batas_mm, batas_s=300):
    """Tunggu sampai level hulu & hilir di bawah batas_mm (pompa sudah dimatikan interlock)."""
=======
def tunggu_level_turun(rek, batas_cm, batas_s=300):
    """Tunggu sampai level hulu & hilir di bawah batas_cm (pompa sudah dimatikan interlock)."""
>>>>>>> 1a3f61a78ef66635483882a51f64ca0758a9f381
    t0 = time.time()
    while time.time() - t0 < batas_s:
        d, umur = data_terakhir()
        if d and umur < DATA_BASI_S:
<<<<<<< HEAD
            hu, hi = d.get("level_hulu_mm"), d.get("level_hilir_mm")
            if hu is not None and hi is not None and hu < batas_mm and hi < batas_mm:
                return True
            print(f"\r  [alarm] tunggu level < {batas_mm} mm | hulu {hu} hilir {hi} mm | {d.get('mode')}   ",
=======
            hu, hi = d.get("level_hulu_cm"), d.get("level_hilir_cm")
            if hu is not None and hi is not None and hu < batas_cm and hi < batas_cm:
                return True
            print(f"\r  [alarm] tunggu level < {batas_cm} cm | hulu {hu} hilir {hi} cm | {d.get('mode')}   ",
>>>>>>> 1a3f61a78ef66635483882a51f64ca0758a9f381
                  end="", flush=True)
        time.sleep(1)
    return False


def jalankan_kondisi(rek, cid, run_ke, t_trans, t_stabil, ulang_saat_luap=False, maks_luap=3, level_lanjut=50):
    """Return True bila selesai, False bila dibatalkan.
    ulang_saat_luap=True (dipakai perintah k): bila interlock luap aktif, tunggu alarm selesai
    (pintu dibuka, level turun, ESP32 kembali AUTO), lalu LANJUTKAN kondisi yang sama dengan
    sisa waktu rekam. Data saat alarm tetap tersimpan dengan fase 'alarm' dan tanpa label."""
    label = KONDISI[cid][0]
    sisa_stabil, n_luap = t_stabil, 0
    while True:
        with kunci:
            st.update(cid=cid, label=label, run=run_ke, fase="transisi",
                      notes=f"setelah_luap_{n_luap}" if n_luap else "")
        atur_kondisi(cid)
        aksi = "LANJUT" if n_luap else "MULAI"
        rek.event(f"{aksi} {cid} ({label}) run {run_ke}: pompa {POMPA_PCT[KONDISI[cid][1]]}% "
                  f"pintu {KONDISI[cid][2]}% rekam {sisa_stabil}s")
        status, sisa_stabil, d = _jalani_fase(cid, t_trans, sisa_stabil)
        if status == "ok":
            break
        info = f"mode {d.get('mode')} / {d.get('kondisi')}"
        if status == "stop" or not ulang_saat_luap or n_luap >= maks_luap:
            alasan = "dihentikan (STOP)" if status == "stop" else (
                f"luap sudah {n_luap + 1}x" if ulang_saat_luap else "interlock luap")
            rek.event(f"BATAL {cid}: {info} - {alasan}")
            with kunci:
                st.update(cid="", label="", fase="idle", notes="")
            kirim("gate=100")
            return False
        n_luap += 1
        with kunci:
            st.update(fase="alarm", notes=f"luap_{n_luap}")     # baris saat alarm: tanpa label
        rek.event(f"LUAP ke-{n_luap} saat {cid} ({info}): tunggu alarm selesai, sisa rekam {sisa_stabil}s")
        kirim("gate=100")                                         # buka pintu agar level turun
        if not tunggu_level_turun(rek, level_lanjut):
<<<<<<< HEAD
            rek.event(f"BATAL {cid}: level tidak turun di bawah {level_lanjut} mm")
=======
            rek.event(f"BATAL {cid}: level tidak turun di bawah {level_lanjut} cm")
>>>>>>> 1a3f61a78ef66635483882a51f64ca0758a9f381
            with kunci:
                st.update(cid="", label="", fase="idle", notes="")
            return False
        if not pastikan_auto(rek):                               # reset + start setelah level aman
            rek.event(f"BATAL {cid}: ESP32 tidak kembali ke AUTO")
            with kunci:
                st.update(cid="", label="", fase="idle", notes="")
            return False
        print()
        if sisa_stabil <= 0:
            break
    with kunci:
        st.update(cid="", label="", fase="idle", notes="")
    rek.event(f"SELESAI {cid} run {run_ke}" + (f" (dengan {n_luap}x luap)" if n_luap else ""))
    return True


# ============================ MENU ============================
BANTUAN = """
Perintah:
  auto          jalankan 1 sesi penuh: 8 kondisi training x ulangan, urutan diacak
  k <ID>        jalankan 1 kondisi (bila luap: tunggu alarm selesai lalu lanjut), mis. 'k S50' atau 'k S100'   (ID: {ids})
  p <0-100>     kalibrasi: set duty pompa %        g <0-100>  set bukaan pintu %
  lihat [detik] tampilkan pembacaan langsung (default 15 s)
  catat <teks>  tambah catatan event (mis. 'catat pakai sumbatan daun')
  stop          hentikan pompa (pintu dibuka)      q          keluar
"""


def main():
    global HOST
    ap = argparse.ArgumentParser(description="Perekam dataset Deteksi Sumbatan")
    ap.add_argument("--sesi", required=True, help="ID sesi, mis. 01")
    ap.add_argument("--operator", default="op1", help="ID anonim operator")
    ap.add_argument("--host", default="sumbatan.local", help="IP ESP32 (lihat Serial Monitor); 'none' = atur manual")
    ap.add_argument("--device", default=None, help="ID perangkat (8 hex di topik MQTT)")
    ap.add_argument("--transisi", type=int, default=30)
    ap.add_argument("--stabil", type=int, default=90)
    ap.add_argument("--ulangan", type=int, default=2)
    ap.add_argument("--folder", default="data/raw")
<<<<<<< HEAD
    ap.add_argument("--level-lanjut", type=float, default=50, help="perintah k: setelah luap, lanjut bila level < nilai ini (mm)")
=======
    ap.add_argument("--level-lanjut", type=float, default=5.0, help="perintah k: setelah luap, lanjut bila level < nilai ini (cm)")
>>>>>>> 1a3f61a78ef66635483882a51f64ca0758a9f381
    ap.add_argument("--maks-luap", type=int, default=3, help="perintah k: batas berapa kali luap sebelum kondisi dibatalkan")
    a = ap.parse_args()
    HOST = None if a.host.lower() == "none" else a.host
    if HOST and "x" in HOST.lower().split(".")[-1] or (a.device and "XXXX" in a.device.upper() and not
                                                       all(ch in "0123456789ABCDEF" for ch in a.device.upper())):
        sys.exit("Ganti contoh '192.168.x.x' / 'XXXXXXXX' dengan IP & ID asli dari Serial Monitor.")

    os.makedirs(a.folder, exist_ok=True)
    sesi = f"S{a.sesi}"
    rek = Perekam(os.path.join(a.folder, f"sesi_{a.sesi}.csv"),
                  os.path.join(a.folder, f"sesi_{a.sesi}_events.csv"), sesi, a.operator)
    client = buat_mqtt(rek, a.device)
    rek.event(f"logger mulai; host={HOST}; pompa={POMPA_PCT}; transisi={a.transisi}s stabil={a.stabil}s")
    print(BANTUAN.format(ids=", ".join(KONDISI)))

    try:
        while True:
            try:
                cmd = input(f"\n[{sesi} | {st['n_baris']} baris] > ").strip()
            except EOFError:
                break
            if not cmd:
                continue
            bag = cmd.split(maxsplit=1)
            c0, arg = bag[0].lower(), (bag[1] if len(bag) > 1 else "")
            if c0 in ("python", "cd", "pip"):
                print("  Ini perintah Command Prompt, bukan perintah logger. Ketik 'q' dulu untuk keluar."); continue
            try:
                if c0 == "q":
                    break
                elif c0 == "auto":
                    urutan = KONDISI_TRAINING * a.ulangan
                    random.shuffle(urutan)
                    menit = len(urutan) * (a.transisi + a.stabil) / 60
                    print(f"  Urutan: {' '.join(urutan)}  (~{menit:.0f} menit)")
                    if input("  Mulai? (y/n) ").lower() != "y":
                        continue
                    rek.event("AUTO urutan: " + " ".join(urutan))
                    if not pastikan_auto(rek):
                        continue
                    hitung = {}
                    for cid in urutan:
                        hitung[cid] = hitung.get(cid, 0) + 1
                        if not jalankan_kondisi(rek, cid, hitung[cid], a.transisi, a.stabil):
                            print("\n  Menunggu level turun lalu lanjut ...")
                            if not pastikan_auto(rek):
                                break
                    kirim("stop")
                    rek.event("AUTO selesai")
                elif c0 == "k":
                    cid = arg.upper()
                    if cid not in KONDISI:
                        print(f"  ID tidak dikenal. Pilihan: {', '.join(KONDISI)}"); continue
                    if pastikan_auto(rek):
                        jalankan_kondisi(rek, cid, 1, a.transisi, a.stabil, ulang_saat_luap=True, maks_luap=a.maks_luap,
                                         level_lanjut=a.level_lanjut)
                elif c0 in ("p", "g"):
                    if c0 == "p":
                        pastikan_auto(rek)
                    with kunci:
                        st["fase"] = "kalibrasi"
                    print("  ", kirim(f"{'pump' if c0 == 'p' else 'gate'}={int(arg)}"))
                    rek.event(f"kalibrasi {c0}={arg}")
                elif c0 == "lihat":
                    for i in range(int(arg or 15) * 2, 0, -1):
                        tampil("[lihat]", i // 2); time.sleep(0.5)
                    print()
                elif c0 == "catat":
                    rek.event("CATATAN: " + arg)
                elif c0 == "stop":
                    print("  ", kirim("stop"))
                    with kunci:
                        st.update(cid="", label="", fase="idle")
                else:
                    print(BANTUAN.format(ids=", ".join(KONDISI)))
            except KeyboardInterrupt:
                kirim("stop")
                with kunci:
                    st.update(cid="", label="", fase="idle", notes="")
                rek.event("DIHENTIKAN operator (Ctrl+C) -> pompa stop")
    finally:
        rek.event("logger selesai")
        client.loop_stop(); client.disconnect()
        print(f"Data tersimpan di {a.folder}/sesi_{a.sesi}.csv")


if __name__ == "__main__":
    main()