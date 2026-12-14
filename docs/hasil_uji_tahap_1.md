# Catatan verifikasi Tahap 1
- Python unittest: 11 lulus, 4 dilewati (Flask belum tersedia; instalasi dependency tidak berhasil di lingkungan pembuatan ZIP). Termasuk konversi mm/cm, invalid, stale, status kontrol/ML terkunci, gateway update atomik dan gangguan dengan mock.
- Node.js: 10 lulus, 0 gagal; sintaks semua modul JS lolos.
- Python compileall dan parsing JSON konfigurasi: lolos.
- Browser Chromium: pengujian end-to-end belum dapat dijalankan karena navigasi localhost diblokir kebijakan lingkungan (ERR_BLOCKED_BY_ADMINISTRATOR). Tidak ada klaim tampilan diverifikasi di browser.
- Firmware: perubahan source ditinjau, belum dikompilasi Arduino IDE atau diuji fisik. Pin, ambang dan kalibrasi asli dipertahankan, HTTP command dinonaktifkan, START/RESET mensyaratkan level valid dan pompa berhenti saat sensor invalid dalam AUTO. Pengaman bak rendah dan watchdog komunikasi belum tersedia. Jangan gunakan sebagai bukti keselamatan alat.
- Firebase: rules belum diuji emulator atau dipublish. Autentikasi dan transfer ke akun sebenarnya belum diuji. Gateway diuji dengan mock saja.
- PythonAnywhere/Netlify: konfigurasi disediakan; belum deploy. ML belum tersedia.
