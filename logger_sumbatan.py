#!/usr/bin/env python3
"""
logger_sumbatan.py  v2 - perekam dataset primer Deteksi Sumbatan (Topik 1 UAS IoTxML)

Alur: ESP32 --MQTT (broker.emqx.io)--> program ini --> data/raw/sesi_XX.csv
Program juga mengatur pompa & pintu lewat API web ESP32 (http://<IP>/api/cmd),
sehingga label selalu cocok dengan kondisi fisik yang benar-benar dipasang.

Yang baru di v2:
  * DATA SEIMBANG: setiap kondisi direkam sampai jumlah baris stabil yang SAMA (bawaan 90 baris = 90 detik),
    dihitung dari data yang benar-benar masuk, bukan dari jam. Kalau ada data hilang, waktunya ditambah.
  * AMAN SAAT LUAP (mode auto & k): bila level mendekati batas, laptop berbunyi peringatan. Bila interlock
    ESP32 aktif (alarm/buzzer menyala, pompa mati), program menaikkan pintu (buka 100 %), menunggu air turun,
    mengembalikan ESP32 ke AUTO, lalu MELANJUTKAN kondisi yang sama sampai jumlah barisnya terpenuhi.
  * Hanya boleh satu program perekam per sesi (mencegah dua jendela menulis file yang sama).
  * Satuan level: cm (sama dengan sesi 01-04). Bila firmware mengirim mm, otomatis dibagi 10.

Install sekali:   pip install paho-mqtt
Jalankan:         python logger_sumbatan.py --sesi 06 --host 192.168.100.31 --device 8B7B8AC8
Lalu ketik:       auto
"""
import argparse, atexit, csv, json, os, random, sys, threading, time
import urllib.parse, urllib.request
from datetime import datetime

try:
    import paho.mqtt.client as mqtt
except ImportError:
    sys.exit("Library belum ada. Jalankan dulu:  pip install paho-mqtt")

# ============================ PENGATURAN ============================
BROKER, PORT = "broker.emqx.io", 1883

# Duty pompa (%) - SAMA dengan sesi 01-05. Jangan diubah selama sesi latih/validasi/uji belum selesai.
POMPA_PCT = {"rendah": 30, "sedang": 40, "tinggi": 45, "maks": 55}

# ID: (label, level pompa, bukaan pintu %).  Tingkat sumbatan = 100 - bukaan pintu.
KONDISI = {
    "N1":   ("normal",        "rendah", 100),
    "N2":   ("normal",        "sedang", 100),
    "A1":   ("aliran_tinggi", "tinggi", 100),
    "A2":   ("aliran_tinggi", "maks",   100),
    "S30":  ("tersumbat",     "sedang",  70),
    "S50":  ("tersumbat",     "sedang",  50),
    "S70":  ("tersumbat",     "sedang",  30),
    "S100": ("tersumbat",     "rendah",   0),
}
KONDISI_TRAINING = ["N1", "N2", "A1", "A2", "S30", "S50", "S70", "S100"]

DATA_BASI_S = 5           # telemetri tidak datang > 5 s -> dianggap putus
LEVEL_VALID_CM = (0, 12)  # rentang valid ultrasonik (tinggi akuarium 12 cm)
BATAS_LUAP_FW_CM = 8.5    # LEVEL_MAKS_CM di firmware (interlock lokal ESP32)
BATAS_PERINGATAN_CM = 8.0 # laptop berbunyi bila level >= ini (sebelum interlock firmware aktif)

KOLOM = ["timestamp", "session_id", "operator", "device_id", "run_ke", "condition_id", "label",
         "tingkat_sumbatan_pct", "fase", "level_hulu_cm", "level_hilir_cm", "flow_in_lpm", "flow_out_lpm",
         "liter_in", "liter_out", "pump_pct", "gate_pct", "mode", "kondisi_fw", "ambil_data", "wifi_rssi",
         "uptime_s", "valid", "notes"]

# ============================ STATUS BERSAMA ============================
kunci = threading.Lock()
st = {"cid": "", "label": "", "fase": "idle", "run": 0, "notes": "", "last": None, "t_last": 0.0,
      "device": None, "n_baris": 0, "n_stabil": 0, "sisa_target": 0, "peringatan": False}


def ts():
    return datetime.now().isoformat(timespec="milliseconds")


def bunyi(kali=3):
    """Bunyi peringatan di laptop (Windows: winsound; lainnya: karakter bel)."""
    try:
        import winsound
        for _ in range(kali):
            winsound.Beep(1500, 250)
    except Exception:
        print("\a" * kali, end="", flush=True)


class Perekam:
    def __init__(self, path_data, path_event, sesi, operator, paksa=False):
        self.kunci_file = path_data + ".lock"
        try:   # satu sesi hanya boleh direkam oleh satu program
            fd = os.open(self.kunci_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {ts()}".encode()); os.close(fd)
        except FileExistsError:
            if not paksa:
                sys.exit(f"\n!! Sesi ini sedang direkam program lain (ada file {self.kunci_file}).\n"
                         f"   Tutup jendela perekam yang lain. Kalau yakin tidak ada yang berjalan "
                         f"(mis. program sebelumnya tertutup paksa), hapus file .lock itu atau tambahkan --paksa.")
        atexit.register(self.lepas)
        if os.path.exists(path_data):
            with open(path_data, encoding="utf-8") as fh:
                hdr = fh.readline().strip().split(",")
            if hdr != KOLOM:
                sys.exit(f"\n!! {path_data} sudah ada dengan kolom berbeda (versi logger lain).\n"
                         f"   Pakai nomor sesi baru agar file tidak tercampur.")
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

    def lepas(self):
        try:
            os.remove(self.kunci_file)
        except OSError:
            pass

    def baris(self, row):
        self.w.writerow(row); self.f.flush()

    def event(self, teks):
        self.we.writerow([ts(), self.sesi, teks]); self.fe.flush()
        print(f"\n  [EVENT] {teks}")


def _angka(v):
    if v is None or v == "":
        return None
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        return None


def samakan_kolom(d):
    """Firmware lama mengirim level dalam mm -> ubah ke cm. Angka berbentuk teks -> float."""
    for pos in ("hulu", "hilir"):
        cm, mm = f"level_{pos}_cm", f"level_{pos}_mm"
        if d.get(cm) is None and d.get(mm) is not None:
            v = _angka(d[mm]); d[cm] = None if v is None else round(v / 10, 2)
        d[cm] = _angka(d.get(cm))
    for k in ("flow_in_lpm", "flow_out_lpm"):
        d[k] = _angka(d.get(k))
    return d


def cek_valid(d):
    for k in ("level_hulu_cm", "level_hilir_cm"):
        v = d.get(k)
        if v is None or not (LEVEL_VALID_CM[0] <= v <= LEVEL_VALID_CM[1]):
            return 0
    return int(d.get("flow_in_lpm") is not None and d.get("flow_out_lpm") is not None)


# ============================ MQTT ============================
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
            return
        with kunci:
            if st["device"] is None:
                st["device"] = dev
                print(f"\n[MQTT] perangkat terkunci: {dev}  (pakai --device {dev} agar pasti)")
            if dev != st["device"]:
                return                          # abaikan perangkat kelompok lain di broker publik
            st["last"], st["t_last"] = d, time.time()
            fase, valid = st["fase"], cek_valid(d)
            label = st["label"] if fase == "stabil" else ("transisi" if fase == "transisi" else "")
            rek.baris({
                "timestamp": ts(), "session_id": rek.sesi, "operator": rek.operator, "device_id": dev,
                "run_ke": st["run"] if st["cid"] else "", "condition_id": st["cid"], "label": label,
                "tingkat_sumbatan_pct": (100 - KONDISI[st["cid"]][2]) if st["cid"] in KONDISI else "",
                "fase": fase, "level_hulu_cm": d.get("level_hulu_cm"), "level_hilir_cm": d.get("level_hilir_cm"),
                "flow_in_lpm": d.get("flow_in_lpm"), "flow_out_lpm": d.get("flow_out_lpm"),
                "liter_in": d.get("liter_in"), "liter_out": d.get("liter_out"),
                "pump_pct": d.get("pump_pct"), "gate_pct": d.get("gate_pct"),
                "mode": d.get("mode"), "kondisi_fw": d.get("kondisi"), "ambil_data": d.get("ambil_data"),
                "wifi_rssi": d.get("wifi_rssi"), "uptime_s": d.get("uptime_s"),
                "valid": valid, "notes": st["notes"],
            })
            st["n_baris"] += 1
            if fase == "stabil" and valid and d.get("mode") == "AUTO":
                st["n_stabil"] += 1             # hanya baris stabil yang sah yang dihitung -> data seimbang
                if st["n_stabil"] >= st["sisa_target"]:
                    st["fase"] = "selesai"      # target tercapai: baris berikutnya tidak diberi label lagi
            lv = [d.get("level_hulu_cm"), d.get("level_hilir_cm")]
            st["peringatan"] = any(v is not None and v >= BATAS_PERINGATAN_CM for v in lv)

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
        return st["last"], (time.time() - st["t_last"]) if st["t_last"] else 1e9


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


def tampil(prefix, info_sisa):
    d, umur = data_terakhir()
    if d is None or umur > DATA_BASI_S:
        info = "!! DATA PUTUS / BELUM ADA TELEMETRI !!"
    else:
        f = lambda v, n=1: "  -  " if v is None else f"{v:5.{n}f}"
        info = (f"hulu {f(d.get('level_hulu_cm'))} hilir {f(d.get('level_hilir_cm'))} cm | "
                f"Qin {f(d.get('flow_in_lpm'), 2)} Qout {f(d.get('flow_out_lpm'), 2)} | "
                f"pompa {d.get('pump_pct')}% pintu {d.get('gate_pct')}% | {d.get('mode')}")
    print(f"\r  {prefix} {info_sisa} | {info}   ", end="", flush=True)


# ============================ JALANKAN SATU KONDISI ============================
def _jalani(cid, t_trans, target_stabil, sudah_stabil):
    """Transisi t_trans detik, lalu rekam sampai jumlah baris stabil = target_stabil.
    Return (status, jumlah_baris_stabil_terkumpul, data_terakhir)."""
    with kunci:
        st["fase"] = "transisi"
    t_akhir = time.time() + t_trans
    t_peringatan = 0
    while True:
        d, umur = data_terakhir()
        with kunci:
            fase, n, waspada = st["fase"], sudah_stabil + st["n_stabil"], st["peringatan"]
        if d and umur < DATA_BASI_S and d.get("mode") in ("ALARM", "STOP"):
            return ("alarm" if d.get("mode") == "ALARM" else "stop"), n, d
        if umur > 60:                                            # telemetri putus lama -> jangan menunggu selamanya
            return "putus", n, d or {}
        if waspada and time.time() - t_peringatan > 5:          # level mendekati batas -> bunyi di laptop
            t_peringatan = time.time()
            print(f"\n  !! PERINGATAN: level >= {BATAS_PERINGATAN_CM} cm, interlock ESP32 aktif di {BATAS_LUAP_FW_CM} cm")
            bunyi(2)
        if fase == "transisi":
            if time.time() >= t_akhir:
                with kunci:
                    st["fase"], st["n_stabil"], st["sisa_target"] = "stabil", 0, target_stabil - sudah_stabil
                continue
            tampil(f"[transisi] {cid}", f"sisa {int(t_akhir - time.time()):3d}s")
        else:
            if n >= target_stabil:
                return "ok", n, d
            tampil(f"[stabil  ] {cid}", f"{n:3d}/{target_stabil} baris")
        time.sleep(0.5)


def tunggu_level_turun(batas_cm, batas_s=300):
    """Tunggu sampai level hulu & hilir di bawah batas_cm (pompa sudah dimatikan, pintu dinaikkan)."""
    t0 = time.time()
    while time.time() - t0 < batas_s:
        d, umur = data_terakhir()
        if d and umur < DATA_BASI_S:
            hu, hi = d.get("level_hulu_cm"), d.get("level_hilir_cm")
            if hu is not None and hi is not None and hu < batas_cm and hi < batas_cm:
                return True
            print(f"\r  [alarm] pintu dinaikkan, tunggu level < {batas_cm} cm | hulu {hu} hilir {hi} cm | "
                  f"{d.get('mode')}   ", end="", flush=True)
        time.sleep(1)
    return False


def jalankan_kondisi(rek, cid, run_ke, a):
    """Rekam satu kondisi sampai a.stabil baris stabil. Bila luap: alarm, pintu naik, tunggu turun,
    lalu lanjut kondisi yang sama. Return jumlah baris stabil yang terkumpul."""
    label = KONDISI[cid][0]
    terkumpul, n_luap = 0, 0
    d, umur = data_terakhir()
    if not (d and umur < DATA_BASI_S and d.get("mode") == "AUTO"):   # masih alarm/stop dari kondisi sebelumnya
        kirim("gate=100")
        tunggu_level_turun(a.level_lanjut)
        if not pastikan_auto(rek):
            rek.event(f"LEWATI {cid}: ESP32 tidak bisa kembali ke AUTO")
            return 0
        print()
    while True:
        with kunci:
            st.update(cid=cid, label=label, run=run_ke, fase="transisi", n_stabil=0,
                      notes=f"setelah_luap_{n_luap}" if n_luap else "")
        atur_kondisi(cid)
        rek.event(f"{'LANJUT' if n_luap else 'MULAI'} {cid} ({label}) run {run_ke}: pompa "
                  f"{POMPA_PCT[KONDISI[cid][1]]}% pintu {KONDISI[cid][2]}% target {a.stabil} baris stabil"
                  + (f", sudah {terkumpul}" if n_luap else ""))
        status, terkumpul, d = _jalani(cid, a.transisi, a.stabil, terkumpul)
        if status == "ok":
            break
        info = f"mode {d.get('mode')} / {d.get('kondisi')}"
        if status == "stop":
            rek.event(f"BERHENTI {cid}: {info} (tombol/perintah STOP), terkumpul {terkumpul} baris")
            break
        if status == "putus":
            kirim("stop")
            rek.event(f"BATAL {cid}: telemetri MQTT putus > 60 s, pompa dihentikan, terkumpul {terkumpul} baris")
            break
        # ---- LUAP: interlock ESP32 sudah mematikan pompa & menyalakan alarm ----
        n_luap += 1
        with kunci:
            st.update(fase="alarm", notes=f"luap_{n_luap}")      # baris saat alarm: tanpa label
        rek.event(f"LUAP ke-{n_luap} saat {cid} ({info}): alarm, pintu dinaikkan, terkumpul {terkumpul}/{a.stabil}")
        bunyi(3)
        kirim("gate=100")                                          # naikkan pintu agar air cepat turun
        if n_luap > a.maks_luap:
            rek.event(f"BATAL {cid}: sudah luap {n_luap}x, terkumpul {terkumpul}/{a.stabil} baris")
            break
        if not tunggu_level_turun(a.level_lanjut):
            rek.event(f"BATAL {cid}: level tidak turun di bawah {a.level_lanjut} cm")
            break
        if not pastikan_auto(rek):
            rek.event(f"BATAL {cid}: ESP32 tidak kembali ke AUTO")
            break
        print()
    with kunci:
        st.update(cid="", label="", fase="idle", notes="", n_stabil=0)
    rek.event(f"SELESAI {cid} run {run_ke}: {terkumpul}/{a.stabil} baris stabil"
              + (f" (dengan {n_luap}x luap)" if n_luap else ""))
    return terkumpul


# ============================ MENU ============================
BANTUAN = """
Perintah:
  auto          1 sesi penuh: 8 kondisi x ulangan, urutan diacak, tiap kondisi {stabil} baris stabil
  k <ID>        1 kondisi, mis. 'k S100'   (ID: {ids})
  p <0-100>     kalibrasi: set duty pompa %        g <0-100>  set bukaan pintu %
  lihat [detik] tampilkan pembacaan langsung (default 15 s)
  catat <teks>  tambah catatan event (mis. 'catat pakai sumbatan daun')
  stop          hentikan pompa (pintu dibuka)      q          keluar
Saat luap: alarm ESP32 menyala, pompa mati, pintu dinaikkan, tunggu air turun, lalu kondisi DILANJUTKAN.
"""


def main():
    global HOST
    ap = argparse.ArgumentParser(description="Perekam dataset Deteksi Sumbatan v2")
    ap.add_argument("--sesi", required=True, help="ID sesi, mis. 06")
    ap.add_argument("--operator", default="op1", help="ID anonim operator")
    ap.add_argument("--host", default="sumbatan.local", help="IP ESP32 (lihat Serial Monitor); 'none' = atur manual")
    ap.add_argument("--device", default=None, help="ID perangkat (8 hex di topik MQTT)")
    ap.add_argument("--transisi", type=int, default=30, help="detik menunggu air stabil (sama dengan sesi 01-05)")
    ap.add_argument("--stabil", type=int, default=90, help="jumlah baris stabil per kondisi (1 baris = 1 detik)")
    ap.add_argument("--ulangan", type=int, default=2)
    ap.add_argument("--folder", default="data/raw")
    ap.add_argument("--level-lanjut", type=float, default=5.0, help="setelah luap, lanjut bila level < ini (cm)")
    ap.add_argument("--maks-luap", type=int, default=5, help="batas luap per kondisi sebelum dibatalkan")
    ap.add_argument("--paksa", action="store_true", help="abaikan file .lock (hanya bila yakin tidak ada perekam lain)")
    a = ap.parse_args()
    HOST = None if a.host.lower() == "none" else a.host
    if (HOST and "x" in HOST.lower().split(".")[-1]) or (a.device and not all(
            ch in "0123456789ABCDEF" for ch in a.device.upper())):
        sys.exit("Ganti contoh '192.168.x.x' / 'XXXXXXXX' dengan IP & ID asli dari Serial Monitor.")

    os.makedirs(a.folder, exist_ok=True)
    sesi = f"S{a.sesi}"
    rek = Perekam(os.path.join(a.folder, f"sesi_{a.sesi}.csv"),
                  os.path.join(a.folder, f"sesi_{a.sesi}_events.csv"), sesi, a.operator, a.paksa)
    client = buat_mqtt(rek, a.device)
    rek.event(f"logger v2 mulai; host={HOST}; pompa={POMPA_PCT}; transisi={a.transisi}s; "
              f"target {a.stabil} baris stabil/kondisi; maks luap {a.maks_luap}; lanjut < {a.level_lanjut} cm")
    print(BANTUAN.format(ids=", ".join(KONDISI), stabil=a.stabil))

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
            if c0 in ("python", "cd", "pip", "git"):
                print("  Ini perintah Command Prompt, bukan perintah logger. Ketik 'q' dulu untuk keluar."); continue
            try:
                if c0 == "q":
                    break
                elif c0 == "auto":
                    urutan = KONDISI_TRAINING * a.ulangan
                    random.shuffle(urutan)
                    menit = len(urutan) * (a.transisi + a.stabil) / 60
                    print(f"  Urutan: {' '.join(urutan)}  (minimal ~{menit:.0f} menit, lebih lama bila ada luap)")
                    if input("  Mulai? (y/n) ").lower() != "y":
                        continue
                    rek.event("AUTO urutan: " + " ".join(urutan))
                    if not pastikan_auto(rek):
                        continue
                    hitung, hasil = {}, {}
                    for cid in urutan:
                        hitung[cid] = hitung.get(cid, 0) + 1
                        hasil[cid] = hasil.get(cid, 0) + jalankan_kondisi(rek, cid, hitung[cid], a)
                        d, umur = data_terakhir()
                        if not (d and umur < DATA_BASI_S and d.get("mode") == "AUTO") and not pastikan_auto(rek):
                            break
                    kirim("stop")
                    target = a.stabil * a.ulangan
                    ringkas = " | ".join(f"{c} {hasil.get(c, 0)}/{target}" for c in KONDISI_TRAINING)
                    rek.event("AUTO selesai. Baris stabil per kondisi: " + ringkas)
                    kurang = [c for c in KONDISI_TRAINING if hasil.get(c, 0) < target]
                    if kurang:
                        print(f"  Kondisi yang belum penuh: {', '.join(kurang)}. Bisa disusulkan dengan 'k <ID>'.")
                elif c0 == "k":
                    cid = arg.upper()
                    if cid not in KONDISI:
                        print(f"  ID tidak dikenal. Pilihan: {', '.join(KONDISI)}"); continue
                    if pastikan_auto(rek):
                        jalankan_kondisi(rek, cid, 1, a)
                elif c0 in ("p", "g"):
                    if c0 == "p":
                        pastikan_auto(rek)
                    with kunci:
                        st["fase"] = "kalibrasi"
                    print("  ", kirim(f"{'pump' if c0 == 'p' else 'gate'}={int(arg)}"))
                    rek.event(f"kalibrasi {c0}={arg}")
                elif c0 == "lihat":
                    for i in range(int(arg or 15) * 2, 0, -1):
                        tampil("[lihat]", f"sisa {i // 2:3d}s"); time.sleep(0.5)
                    print()
                elif c0 == "catat":
                    rek.event("CATATAN: " + arg)
                elif c0 == "stop":
                    print("  ", kirim("stop"))
                    with kunci:
                        st.update(cid="", label="", fase="idle")
                else:
                    print(BANTUAN.format(ids=", ".join(KONDISI), stabil=a.stabil))
            except KeyboardInterrupt:
                kirim("stop")
                with kunci:
                    st.update(cid="", label="", fase="idle", notes="")
                rek.event("DIHENTIKAN operator (Ctrl+C) -> pompa stop, pintu dibuka")
    finally:
        rek.event("logger selesai")
        client.loop_stop(); client.disconnect()
        rek.lepas()
        print(f"Data tersimpan di {a.folder}/sesi_{a.sesi}.csv")


if __name__ == "__main__":
    main()
