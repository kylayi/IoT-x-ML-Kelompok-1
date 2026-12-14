# AquaFlow
Sistem Deteksi Sumbatan pada Miniatur Saluran Air Berbasis Internet of Things (IoT) dan Machine Learning (ML)

## Pengenalan

AquaFlow merupakan proyek Ujian Akhir Semester (UAS) IoT × Machine Learning tahun 2026 oleh Kelompok 1, Program Studi Mekatronika dan Kecerdasan Buatan, Universitas Pendidikan Indonesia Kampus di Purwakarta. Pengembangan dibagi menjadi tiga bidang: Hardware, Machine Learning, dan Software.

Repository ini merupakan dokumentasi source code dashboard, fondasi backend, serta komponen pembelajaran mesin dan perangkat keras yang tersedia. Sebagian file merupakan referensi pengembangan terdahulu. Status setiap komponen dijelaskan di bawah agar implementasi yang tersedia tidak disamakan dengan sistem operasional yang dijalankan secara terpisah oleh anggota kelompok.

## Pendahuluan

Sumbatan pada saluran air dapat mengakibatkan penahanan aliran dan peningkatan ketinggian air di hulu. Namun, kenaikan tinggi air juga dapat disebabkan oleh bertambahnya debit masuk tanpa adanya sumbatan. Oleh karena itu, sistem memanfaatkan dua pengukuran ketinggian dan dua pengukuran debit untuk membedakan kedua kondisi tersebut.

AquaFlow menggunakan ESP32 sebagai perangkat akuisisi sensor, MQTT sebagai jalur telemetri, Python untuk pemrosesan dan klasifikasi, Firebase Realtime Database untuk menyimpan keluaran pemrosesan, dan dashboard web untuk visualisasi. Model ML klasik mengelompokkan kondisi saluran menjadi `normal`, `aliran_tinggi`, dan `tersumbat`. Pengendalian pompa serta pintu air dirancang melalui jalur HTTP lokal yang terpisah dari telemetri dan dashboard publik.

Tujuan proyek adalah mengintegrasikan pengukuran fisik, komunikasi IoT, klasifikasi ML, penyimpanan hasil, dan penyajian informasi dalam satu prototipe akademik. Sistem ini tidak ditujukan sebagai perangkat pengendalian banjir atau alat keselamatan industri.

## Fitur-Fitur Utama

| Tab dashboard | Fungsi |
| --- | --- |
| Informasi Hardware | Menampilkan debit masuk/keluar (L/menit), level hulu/hilir (cm), grafik tren, kondisi perangkat, rasio aliran, dan kualitas data. |
| History/Log | Menampilkan riwayat pengukuran dan kejadian, filter waktu/validitas, pagination, serta ekspor CSV. |
| Klasifikasi dan Prediksi | Menampilkan kelas terkini, waktu prediksi, distribusi kelas historis, riwayat prediksi, dan confidence/probabilitas apabila disediakan oleh program ML. |
| Kontrol & Koneksi | Menyediakan akses operator lokal melalui gateway Python dan kode sesi sementara. Tersedia pada mode Firebase, tetapi kontrol terkunci sebelum sesi operator diaktifkan. |

Dashboard memiliki mode simulasi untuk demonstrasi UI dan mode Firebase untuk membaca data aktual. Mode simulasi menghasilkan data contoh, bukan hasil eksperimen fisik atau prediksi model terlatih. Pada mode Firebase, tiga tab monitoring tidak memerlukan login pengguna apabila aturan baca publik untuk data yang disetujui sudah tersedia. Kontrol aktuator tidak menggunakan hak tulis Firebase maupun broker MQTT publik.

Dashboard menandai data kedaluwarsa, sensor tidak valid, pengumpulan data, dan kondisi tidak aktif. Nilai yang tidak tersedia ditampilkan sebagai tanda `—`. Distribusi kelas menunjukkan frekuensi hasil klasifikasi historis, bukan akurasi model atau ramalan waktu sumbatan mendatang.

## Arsitektur Sistem

### Jalur monitoring

```mermaid
flowchart LR
    A[Sensor dan ESP32] -->|Telemetri MQTT| B[Broker MQTT]
    B -->|Subscribe| C[Python inferensi lokal]
    C -->|Keluaran pengukuran dan klasifikasi| D[(Firebase RTDB)]
    D -->|Web SDK, baca saja| E[Dashboard web Netlify]
```

Program inferensi operasional MQTT berjalan pada laptop berdasarkan rancangan kelompok. Program tersebut menerima telemetri, menyiapkan jendela data, menjalankan klasifikasi, dan mengirim keluaran pemrosesan ke Firebase. File worker MQTT operasional tersebut belum tercakup dalam snapshot ini. `app/api_backend/inference.py` adalah modul fungsi inferensi, bukan subscriber MQTT yang berjalan kontinu.

PythonAnywhere merupakan hosting backend Flask tambahan. Frontend saat ini membaca Firebase secara langsung dan tidak memanggil REST API PythonAnywhere sebagai sumber monitoring. Menjalankan server Flask atau mengakses `/health` tidak membuktikan bahwa inferensi atau MQTT sedang berjalan.

### Jalur pengendalian lokal

```mermaid
flowchart LR
    A[Dashboard web] -->|Sesi operator di browser| B[Gateway Python pada laptop]
    B -->|HTTP pada Wi-Fi privat| C[ESP32]
    C --> D[Pompa dan pintu air]
```

Gateway lokal di `scripts/local_dashboard.py` mengikat layanan pada alamat loopback, memeriksa origin dashboard, dan menggunakan kode sesi sementara yang dibuat saat dijalankan. Mode awal hanya baca. Pengoperasian fisik memerlukan firmware yang tepat, validasi sensor, pengaman lokal, dan persetujuan operator. Tidak boleh membuka port kontrol ESP32 atau gateway ke internet.

## Teknologi yang Digunakan

| Komponen | Teknologi |
| --- | --- |
| Mikrokontroler | ESP32 DevKit V1 |
| Sensor ketinggian | 2 × HC-SR04, hulu dan hilir |
| Sensor debit | 2 × YF-S201, masuk dan keluar |
| Komunikasi telemetri | MQTT |
| Komunikasi kontrol | HTTP lokal |
| Pemrosesan dan ML | Python, NumPy, pandas, scikit-learn, Joblib |
| Database | Firebase Realtime Database |
| Backend tambahan | Flask, Firebase Admin SDK; target hosting PythonAnywhere |
| Frontend | HTML, CSS, JavaScript, Firebase Web SDK |
| Hosting frontend | Netlify |
| Eksperimen | Jupyter Notebook/Google Colab |

**Catatan firmware:** file `hardware/Deteksi_Sumbatan/Deteksi_Sumbatan.ino` dalam repository ini masih firmware referensi v1.0.2 (level dalam mm, pintu servo SG90, kontrol web dinonaktifkan). Gateway lokal v2.6 dirancang untuk firmware tim Hardware yang berbeda, v1.1.0/PCB v3.3 (level cm dan motor pintu). Firmware MQTT yang sesuai dengan gateway belum ada dalam snapshot ini. Jangan melakukan flashing firmware referensi ke prototipe final atau mengaktifkan kontrol dengan kontrak satuan/aktuator yang salah.

## Machine Learning

### Persiapan data

Notebook mencatat penggunaan data primer dari prototipe, dengan target label berdasarkan skenario pengujian fisik. Data dikelompokkan berdasarkan sesi agar pembagian pelatihan, validasi, dan pengujian tidak dilakukan secara acak per baris.

| Tahap | Sesi yang direncanakan dalam notebook |
| --- | --- |
| Latih | S01–S05, S09, S10 |
| Validasi | S06, S07 |
| Uji akhir | S08 |

Notebook menyatakan S09 tidak menyumbangkan data latih pada pilihan kondisi final; dari S10 hanya kondisi A2 yang dipakai. Skema B membatasi kelas sumbatan dalam pelatihan pada kondisi sumbatan penuh (S100). Kondisi sumbatan parsial digunakan untuk analisis tambahan, bukan kelas yang telah terbukti dapat dikenali secara umum.

Rekaman dibersihkan dari duplikasi dan baris rusak; satuan level diseragamkan ke cm. Jendela berisi 10 sampel (target sampling 1 Hz) dengan pergeseran 2 detik pada penyiapan data training. Nilai pengaturan pompa, pintu, tingkat sumbatan, dan label tidak digunakan sebagai fitur agar mengurangi risiko kebocoran label.

### Ekstraksi fitur

| Kelompok | Fitur |
| --- | --- |
| Ketinggian air (8) | `hulu_mean`, `hilir_mean`, `dL_mean`, `dL_std`, `hulu_slope`, `hilir_slope`, `hulu_std`, `hilir_std` |
| Debit air (6) | `qin_mean`, `qout_mean`, `qin_std`, `qout_std`, `rasio_q`, `selisih_q` |

### Model klasifikasi

Artefak yang disertakan mereferensikan kelas `dua_tahap.DuaTahap`, yaitu model regresi logistik dua tahap. Tahap pertama membedakan sumbatan dan bukan sumbatan menggunakan delapan fitur level. Tahap kedua membedakan normal dan aliran masuk tinggi dengan 14 fitur. Notebook dan metadata mencatat parameter C1 = 0,001 dan C2 = 1, dengan pipeline imputasi median serta standardisasi.

### Hasil evaluasi yang dilaporkan tim ML

| Metrik | Satu tahap | Dua tahap |
| --- | ---: | ---: |
| F1-makro validasi | 96,28% | 95,57% |
| Recall sumbatan validasi | 94,34% | 94,34% |
| F1-makro uji S08 | 100,00% | 98,51% |
| Recall sumbatan uji S08 | 100,00% | 100,00% |
| Rata-rata F1 validasi silang per sesi | 85,02% | 85,40% |
| Waktu prediksi yang dilaporkan | 1,73 ms | 3,91 ms |

Sumber: `artifacts/metadata.json` dan notebook eksperimen. Angka merupakan hasil yang dilaporkan dalam artefak proyek, bukan pengujian ulang repository ini. Waktu prediksi model tidak sama dengan latensi IoT end-to-end. Hasil pada sesi uji terbatas tidak menjamin generalisasi untuk kondisi, tingkat sumbatan, atau instalasi berbeda. Model dua tahap dikembangkan untuk mengurangi ketergantungan keputusan sumbatan pada debit masuk; metadata juga menunjukkan variasi performa antar sesi dan alarm palsu.

**Reproduksibilitas:** modul `dua_tahap.py` yang dirujuk artefak, dataset CSV primer, dan worker MQTT belum ada dalam snapshot. Notebook memuat definisi kelas dua tahap, tetapi model Joblib memerlukan modul Python yang dapat diimpor dengan nama sesuai saat penyimpanan. `src/train.py` berisi eksperimen model pembanding dan dapat menimpa artefak; jangan menjalankannya untuk menggantikan model dua tahap tanpa sinkronisasi tim ML. Pemuatan model belum diverifikasi. Hanya muat Joblib dari sumber tepercaya karena deserialisasi dapat mengeksekusi kode.

## Isi Repository

```text
AquaFlow/
├── app/
│   ├── api_backend/
│   │   ├── __init__.py
│   │   ├── config.py
│   │   ├── control.py
│   │   ├── data_validator.py
│   │   ├── firebase_client.py
│   │   ├── inference.py
│   │   └── main.py
│   └── api_ui/
│       ├── index.html
│       ├── styles.css
│       ├── app.js
│       ├── config.js
│       ├── firebase-config.js
│       ├── firebase-adapter.js
│       ├── data-model.js
│       ├── demo-source.js
│       ├── local-control.js
│       ├── package.json
│       ├── sample-reading.json
│       └── README.md
├── artifacts/
│   ├── metadata.json
│   └── model.joblib
├── data/
│   └── data_dictionary.md
├── docs/
│   └── hasil_uji_tahap_1.md
├── firebase/
│   └── database.example.json
├── hardware/
│   ├── Deteksi_Sumbatan/Deteksi_Sumbatan.ino
│   └── kalibrasi_flow/kalibrasi_flow.ino
├── notebooks/
│   └── ML_Deteksi_Sumbatan.ipynb
├── scripts/
│   ├── __init__.py
│   ├── local_dashboard.py
│   ├── hardware_gateway.py
│   ├── export_dataset.py
│   └── test_*.py
├── src/
│   ├── __init__.py
│   ├── features.py
│   └── train.py
├── tests/
├── netlify.toml
├── requirements.txt
├── LICENSE
└── README.md
```

Cache Python, file environment aktual, data penelitian privat, dan kredensial tidak termasuk dalam struktur publik yang disarankan. `data/raw/`, `logger_sumbatan.py`, `upload_ota.bat`, `secrets_example.h`, dan firmware MQTT terbaru disebut pada dokumentasi hardware kelompok, tetapi belum tersedia dalam snapshot repository dashboard ini.

| Direktori/file | Keterangan |
| --- | --- |
| `app/api_ui/` | Frontend statis, visualisasi, pemetaan data, dan UI sesi kontrol lokal. |
| `app/api_backend/` | Fondasi Flask dan modul inferensi; sebagian akses database masih mengikuti kontrak lama. |
| `artifacts/` | Artefak model dan metadata evaluasi yang dilaporkan. |
| `hardware/` | Firmware referensi lama dan program kalibrasi sensor debit. |
| `notebooks/` | Eksplorasi, pelabelan, penyiapan fitur, evaluasi, dan pengembangan model. |
| `src/` | Fungsi penyiapan data/fitur dan pelatihan model pembanding. |
| `scripts/local_dashboard.py` | Gateway HTTP lokal untuk operator, bukan server cloud. |
| `scripts/hardware_gateway.py` | Gateway pengujian HTTP lama; bukan jalur MQTT final. |
| `scripts/test_*.py` | Diagnostik backend dan database; sebagian menggunakan koneksi asli apabila dijalankan. |
| `tests/` | Unit test fondasi; test JavaScript masih memerlukan pembaruan. |
| `firebase/database.example.json` | Contoh struktur Tahap 1, bukan database aktual atau Security Rules. |
| `docs/hasil_uji_tahap_1.md` | Catatan historis, bukan hasil pengujian final. |

## Persiapan dan Cara Menjalankan

### 1. Menjalankan dashboard simulasi (disarankan untuk reviewer)

Tidak membutuhkan akun Firebase, kredensial cloud, model ML, atau alat fisik. Gunakan salinan repository publik dan ubah `source` pada `app/api_ui/config.js` menjadi `'demo'`. Pertahankan label simulasi agar tidak disalahartikan sebagai data penelitian.

Dari root repository, jalankan:

```powershell
python -m http.server 4173 --bind 127.0.0.1 --directory app/api_ui
```

Buka `http://127.0.0.1:4173/` di browser. Gunakan pilihan skenario simulasi. Tekan `Ctrl+C` di terminal untuk menghentikan server. Tab kontrol lokal tidak dimuat pada mode demo.

### 2. Mode monitoring data aktual (khusus pengelola)

1. Siapkan Firebase Web App milik sendiri dan isi `app/api_ui/firebase-config.js` pada salinan deployment privat. Jangan memasukkan Service Account JSON, token, atau password ke frontend.
2. Pada `app/api_ui/config.js`, gunakan `source: 'firebase'` dan `transport: 'firebase'`, kemudian sesuaikan device ID serta path dengan keluaran Python yang sebenarnya.
3. Atur Security Rules untuk mengizinkan pembacaan hanya pada node monitoring yang memang boleh dipublikasikan; jangan izinkan tulis publik. Bila record memuat informasi internal, gunakan node publik yang telah disaring atau API baca yang sesuai.
4. Jalankan worker inferensi operasional tim ML dan perangkat yang telah diverifikasi. Worker tersebut harus menulis keluaran ke database yang dipantau.
5. Jalankan frontend atau buka deployment sendiri. Pastikan waktu data berubah ketika perangkat aktif dan status kedaluwarsa muncul ketika pembaruan berhenti.

Struktur logis keluaran yang didukung:

```text
sumbatan/
└── {deviceId}/
    ├── terkini/  # keluaran sensor, status, kelas jika tersedia
    ├── riwayat/  # catatan pengukuran dan kelas historis
    └── kejadian/ # kejadian sistem yang disetujui untuk ditampilkan
```

Frontend membaca maksimal 1.000 record terakhir per koleksi, menurut key database. Pilihan rentang waktu bukan jaminan bahwa seluruh rekaman dalam rentang tersebut telah dimuat. Dashboard tidak menyimpan payload MQTT mentah ke Firebase dan tidak melakukan prediksi ML sendiri.

### 3. Deployment frontend

Gunakan repository GitHub yang memang dimaksudkan untuk deployment, terpisah dari salinan publik akademik bila konfigurasinya berbeda. Di Netlify, import repository dan gunakan branch produksi yang sesuai.

| Pengaturan | Nilai |
| --- | --- |
| Base directory | Root repository |
| Build command | Kosong |
| Publish directory | `app/api_ui` |
| Konfigurasi | `netlify.toml` |

Frontend merupakan situs statis; tidak diperlukan instalasi Python di Netlify. Environment variable Netlify tidak otomatis disuntikkan ke file JavaScript statis tanpa proses build. Jangan menaruh rahasia server di file yang disajikan browser.

### 4. Backend tambahan dan ML

Untuk pengembangan pada komputer sendiri, buat virtual environment dan pasang dependensi fondasi:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

`requirements.txt` belum lengkap untuk modul ML. Selain dependensi dasar, diperlukan Joblib, NumPy dan scikit-learn yang kompatibel dengan model (artefak mereferensikan scikit-learn 1.6.1); training/notebook juga memerlukan pandas, Matplotlib, dan dependensi sesuai notebook. MQTT worker terpisah membutuhkan Paho MQTT. Gunakan versi terverifikasi dari tim ML; jangan memuat model atau melatih ulang tanpa modul kelas dan dataset yang sesuai.

Setelah dependensi yang diperlukan tersedia, server Flask dapat dijalankan dengan:

```powershell
python -m app.api_backend.main
```

Endpoint `/health` merupakan pemeriksaan layanan dasar. API data memerlukan token operator yang sah dan masih menggunakan struktur `devices/` lama; endpoint prediksi belum mengembalikan data aktual. Backend ini tidak wajib untuk pembacaan dashboard melalui Firebase. Simpan `.env` dan Service Account hanya di lingkungan privat. Jangan menjalankan script diagnostik yang menulis database terhadap project produksi tanpa izin.

### 5. Kontrol lokal (operator, bukan reviewer umum)

Fitur ini memerlukan firmware terbaru yang sesuai dengan kontrak gateway v2.6, perangkat fisik yang telah diuji, laptop satu Wi-Fi privat dengan ESP32, serta browser yang mendukung akses jaringan lokal. Pada salinan deployment operator, origin gateway harus sama dengan domain dashboard yang diizinkan. Gunakan mode hanya baca untuk pemeriksaan awal. Kode sesi dibuat pada terminal saat gateway dijalankan, tidak disimpan di repository.

Jangan mengaktifkan kendali menggunakan firmware referensi yang tercakup dalam snapshot ini. Pengujian fisik, pengaman luapan dan kegagalan sensor, batas gerak pintu, autentikasi endpoint perangkat, serta pemutus daya fisik harus dipastikan terlebih dahulu. STOP bukan pemutus daya darurat; menutup dashboard atau gateway tidak otomatis menghentikan alat.

## Pengujian dan Status Repository

| Pemeriksaan | Status snapshot |
| --- | --- |
| Sintaks Python dan JavaScript, parsing JSON/notebook | Lulus pemeriksaan statis |
| Unit test Python | 11 lulus, 4 dilewati karena Flask tidak tersedia di lingkungan audit |
| Unit test JavaScript | 2 file gagal karena masih mengimpor nama fungsi lama |
| Frontend Firebase | Mode realtime dan pemetaan node tersedia; koneksi aktual tidak diuji ulang dalam audit |
| Model dua tahap | Artefak dan metadata tersedia; modul kelas yang dibutuhkan belum ada |
| MQTT worker dan firmware terbaru | Belum tercakup dalam repository ini |
| Kontrol ESP32 fisik | Belum diverifikasi ulang; firmware referensi tidak sesuai gateway |
| Latensi IoT end-to-end | Belum diukur dalam audit ini |

Pengujian Python pada audit dilakukan tanpa menghubungi database aktif; model Joblib tidak dideserialisasi. Untuk menjalankan test lokal setelah dependensi terpasang, gunakan `python -m unittest discover -s tests` dan `node --test tests/*.mjs`. Hasil pengujian Tahap 1 dapat dibaca secara terpisah pada `docs/hasil_uji_tahap_1.md`.

## Keamanan dan Privasi

- Gunakan konfigurasi dummy dan mode simulasi pada salinan publik akademik bila project operasional tidak dimaksudkan untuk dibagikan.
- Jangan commit `.env`, Service Account, `secrets.h`, token, password Wi-Fi/OTA, password akun, maupun dataset privat.
- Firebase Web App configuration bukan kredensial administratif; tetap batasi penggunaan key untuk API yang diperlukan serta lindungi data dengan Security Rules dan pengamanan yang sesuai. Informasi yang dikirim ke browser tetap dapat diperiksa melalui source code.
- Broker MQTT publik hanya digunakan untuk telemetri eksperimen; tidak untuk perintah aktuator atau data sensitif.
- Pembatasan sesi pada gateway bukan pengganti autentikasi di perangkat maupun pengaman fisik.
- Periksa output notebook, file biner, cache, izin publikasi data, serta riwayat Git sebelum publikasi. Gunakan repository baru dengan riwayat bersih untuk salinan akademik.

## Pembagian Pengembangan

Hardware bertanggung jawab atas prototipe fisik, sensor, kalibrasi, aktuator, firmware, dan pengaman. Tim Machine Learning bertanggung jawab atas pengumpulan/pelabelan data, eksperimen, evaluasi, model, serta pipeline inferensi. Tim Software bertanggung jawab atas dashboard, pemetaan data, integrasi database, backend tambahan, deployment, dan akses operator lokal.

## Keterbatasan dan Pengembangan Lanjutan

Sinkronisasi firmware MQTT terbaru, worker `inferensi.py`, modul `dua_tahap.py`, dan dependensi yang dipatok diperlukan untuk mereproduksi sistem lengkap. Dokumentasi frontend lama, kontrak database backend, dan unit test JavaScript perlu diselaraskan dengan versi aktual. Evaluasi pada kondisi sumbatan parsial, pengujian pemulihan koneksi, pengukuran latensi end-to-end, dan validasi pengaman hardware tetap menjadi batasan penelitian yang perlu didokumentasikan secara jujur.

## Lisensi

Repository menyertakan lisensi MIT pada file `LICENSE`. Hak publikasi terhadap data, notebook, dan kontribusi anggota kelompok tetap perlu disepakati bersama sebelum distribusi publik.
