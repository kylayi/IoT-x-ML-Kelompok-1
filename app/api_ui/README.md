# AquaFlow Frontend v2.1 — 4 tab, monitoring-only

Paket ini hanya mengganti `app/api_ui/`. Jangan mengunggah atau mengganti folder backend, firmware, ML, database rules, atau `.env`. Tidak ada perintah START/STOP, slider PWM, kontrol servo, penulisan Firebase, ataupun publish MQTT dalam frontend.

## 1. Ganti frontend yang benar

1. Hentikan server frontend lama dengan `Ctrl+C`.
2. Backup `app/api_ui` ke folder di luar root yang disajikan. Untuk mode real, simpan `firebase-config.js` lama dan catat pengaturan `config.js` lama; jangan menyalin seluruh file konfigurasi lama secara otomatis karena mode serta pemetaan baru bisa tertimpa.
3. Ekstrak ZIP. Pindahkan **folder `api_ui` yang ada di dalam ZIP** ke `AquaFlow-IoT-ML/app/`, menggantikan seluruh folder `api_ui` lama. Jangan membuat folder `app/api_ui/api_ui/`.
4. Buka `app/api_ui/index.html` pada VS Code. Cari `FRONTEND V2.1` dan pastikan empat judul navigasi muncul. Untuk mode real, lanjutkan konfigurasi pada bagian 3 dahulu.
5. Jalankan dari root proyek:

```powershell
python -m http.server 4173 --bind 127.0.0.1 --directory app/api_ui
```

6. Buka `http://127.0.0.1:4173/` (bukan URL deployment lama). Tekan `Ctrl+F5`. Jika masih menampilkan menu Ringkasan, Riwayat data, Sistem alat, periksa direktori yang disajikan dan port: jalankan `Get-Location` dan `Get-Content app/api_ui/index.html | Select-String 'FRONTEND V2.1'` dari root, atau lihat View Page Source di browser. Label versi ada di bagian bawah sidebar. File CSS/JS memakai URL versi untuk mengurangi masalah cache.

## 2. Versi simulasi

`config.js` memuat `source: 'demo'`. Tidak membutuhkan Firebase, PythonAnywhere, backend lokal, atau ESP32. Semua data, status koneksi dan kelas adalah contoh. Font web opsional; fallback lokal tersedia jika internet tidak ada. Skenario: normal, aliran masuk tinggi, tersumbat, sensor invalid, dan gangguan koneksi. Kontrol skenario dan jeda hanya bekerja pada data demo. Probabilitas ML tidak disimulasikan sebagai probabilitas asli.

## 3. Versi realtime

`config.js` memuat `source: 'firebase'`. Tidak ada fallback demo. Arsitektur target: ESP32 → MQTT → PythonAnywhere / proses Python → Firebase → Dashboard. Dashboard membaca keluaran Python (bukan riwayat payload MQTT mentah).

A. `firebase-config.js`: isi dengan Web App Config milik project Firebase yang sudah dibuat. Database URL project sudah dipraisi. Ganti `apiKey` dan `appId`, verifikasi `authDomain`, `projectId`, `databaseURL`. Jangan memasukkan password, Service Account JSON, atau private key ke frontend. Setelah dibuka, login dengan akun operator Firebase yang sudah diizinkan membaca node yang diperlukan. Jika muncul permission denied, periksa izin akun/path pada Firebase Console, jangan membuka rules untuk publik.

B. `config.js`: nilai default mengikuti kontrak Tahap 1 (bukan hasil pembacaan database aktual tim ML). Cocokkan path dengan Firebase Console → Realtime Database → Data. Path relatif tanpa slash di awal; `{deviceId}` diganti dengan `deviceId`. Kosongkan path opsional yang memang tidak ada. Jika keluaran Python menyimpan data dan klasifikasi dalam satu record, arahkan `latest` dan `prediction` ke node yang sama, serta `history` dan `predictionHistory` ke koleksi yang sama.

| Nama | Default | Makna |
|---|---|---|
| latest | devices/{deviceId}/latest | keluaran Python terbaru, field sensor bila ada |
| history | devices/{deviceId}/history | koleksi keluaran Python |
| prediction | devices/{deviceId}/predictions/latest | satu hasil prediksi terbaru |
| predictionHistory | devices/{deviceId}/predictions/history | koleksi hasil prediksi |
| health | devices/{deviceId}/health | heartbeat/status eksplisit |
| logs | devices/{deviceId}/logs | koleksi event log jika tersedia |

Default alias sensor: `inletLpm` / `flow_in_lpm`, `outletLpm` / `flow_out_lpm`, `upstreamCm` / `level_hulu_cm`, `downstreamCm` / `level_hilir_cm`. Default label: `label` / `prediction` / `prediksi` / `kelas`. Untuk field lain atau JSON bersarang, set `fields.reading`, `fields.prediction`, `fields.health`, dan `fields.log` dengan nama/path aktual. Contoh **ilustrasi**, bukan klaim format tim ML:

```js
fields: {
  reading: { timestamp: 'timestamp', inletLpm: 'features.qin_mean', outletLpm: 'features.qout_mean', upstreamCm: 'features.hulu_mean', downstreamCm: 'features.hilir_mean' },
  prediction: { timestamp: 'timestamp', label: 'result.label', confidence: 'result.confidence', probabilities: 'result.probabilities' },
  health: { timestamp: 'lastSeen', esp32Online: 'esp32Online', mqttConnected: 'mqttConnected', inferenceOnline: 'inferenceOnline' },
  log: { timestamp: 'timestamp', message: 'message', level: 'level' }
}
```

Jika memang data yang tersedia berupa rata-rata jendela, ubah `measurementDescription` menjadi misalnya `Rata-rata jendela 10 sampel; bukan pembacaan mentah sesaat`. Set `levelUnit` sesuai unit aktual, cm atau mm. Set `confidenceUnit` sesuai representasi model, `fraction` (0–1) atau `percent` (0–100). Waktu harus Unix detik/milidetik atau ISO 8601 dengan zona waktu. Koleksi history default dibaca maksimum 1.000 anak terakhir berdasarkan key; untuk hasil lengkap ekspor dari database/ML sesuai kebijakan kelompok. Jika nama key tidak kronologis, cakupan riwayat perlu diperiksa.

Jika Python hanya menyimpan label dan tidak menyertakan nilai sensor/fitur, tab Hardware memang tidak dapat menampilkan nilai tersebut. Dashboard tidak merekonstruksi sensor dari label dan tidak menyatakan data simulasi sebagai hasil real. Jika timestamp hilang/format tidak dikenal, record tidak dianggap pembacaan yang valid untuk UI.

C. PythonAnywhere API opsional: isi `backendUrl` pada `config.js` (HTTPS sebenarnya). Default `transport: 'firebase'` tetap menggunakan listener Firebase dan melakukan GET `/health` serta GET `/api/status` untuk diagnostik API bila URL diisi. Jika backend yang benar mendukung endpoint read-only Tahap 1, `transport: 'rest'` menggunakan GET `/api/sensors/latest`, `/api/sensors/history?limit=...`, `/api/predictions/latest`, `/api/status`. Endpoint prediction history/log tidak tersedia pada backend Tahap 1 secara default; isi `restEndpoints` hanya jika benar-benar ada. CORS backend yang sudah ada harus mengizinkan origin dashboard. Jangan mengubah backend untuk sekadar demo UI. Jika probe gagal/CORS diblokir, koneksi API ditandai belum terverifikasi, bukan otomatis mati.

D. Status ESP32/broker/inferensi hanya dinyatakan terhubung jika ada heartbeat segar dan nilai eksplisit dari sistem. `.info/connected` menunjukkan koneksi browser ke Firebase saja. GET `/health` tidak membuktikan subscriber MQTT atau inferensi aktif. Timestamp menunjukkan keterkinian keluaran, bukan waktu koneksi semua platform. Ambang stale frontend 30 detik dapat diatur dengan `staleAfterMs`. Dashboard tidak menjalankan atau melatih ML dan tidak mengendalikan aktuator.

## 4. Konten tiap tab

- Informasi Hardware: empat KPI sensor, grafik debit/level, rasio & selisih, status pompa/servo read-only (jika tersedia), validitas, umur data, sesi, RSSI, uptime dan sumber nilai.
- History/Log: statistik record, filter sesi & validitas, rentang waktu, pagination, firmware vs ML terkait, log terpisah, CSV hasil filter.
- Klasifikasi dan Prediksi: label terkini, waktu keluaran & sumber, confidence/probabilitas jika disediakan, distribusi kelas, riwayat, referensi spesifikasi notebook tim ML. Ini klasifikasi kondisi saat ini, bukan peramalan waktu kejadian.
- Konektivitas: diagram alur, status ESP32, EMQX, Python, PythonAnywhere API, Firebase, dashboard; diagnostik path dan konfigurasi.

## 5. Pengujian sebelum deployment

Sintaks JS, 18 assertion pemetaan data, navigasi 4 tab, skenario, filter, mobile dan tampilan browser dengan fixture simulasi, serta real adapter dengan SDK tiruan telah diuji. Browser diuji dengan HTML/CSS dan modul yang digabung untuk pengujian (navigasi HTTP localhost diblokir di lingkungan pembuat). Koneksi Firebase asli, nama path/field tim ML, API PythonAnywhere sebenarnya dan deployment belum diuji. Jika ingin penyesuaian pasti, kirim satu contoh struktur node latest/history/prediction/health dari Console dan URL backend tanpa kredensial rahasia.
