# Data dictionary — AquaFlow v1 (fondasi)
Nilai belum tersedia dihilangkan dari Firebase (null pada RTDB berarti hapus). `floatSafe` tidak dikirim sampai terverifikasi. Rentang valid sementara mengikuti geometri dan sensor nominal firmware, bukan hasil kalibrasi.

| Kolom | Tipe/satuan | Arti |
|---|---|---|
| timestamp | integer Unix ms | Waktu snapshot laptop, bukan waktu sampling ESP32 |
| sessionId | string | ID sesi operator |
| inletLpm, outletLpm | angka L/min | Debit 0–30 sementara; nol bisa valid |
| upstreamCm, downstreamCm | angka cm | Level mm / 10; rentang 0–13,5 sementara |
| rawLevelHuluMm, rawLevelHilirMm | angka mm | Level asli firmware |
| pumpOn | boolean / absen | Duty PWM >0, bukan bukti pompa fisik bergerak |
| pumpDutyPct, gateOpenPct | angka % | Perintah duty dan bukaan; 100 = terbuka |
| sensorValid | boolean | Validasi gateway, bukan diagnosis kesehatan sensor |
| floatImplemented | boolean | false pada firmware saat ini |
| floatSafe | boolean / absen | Belum tersedia |
| hardwareMode, hardwareCondition | string | Status aturan lokal; bukan label ML |
| uptimeSec, wifiRssi | detik, dBm | Status perangkat |
| literIn, literOut | liter | Volume kumulatif firmware |
| source | string | esp32-via-gateway |
| recordId | string | Kunci riwayat pada ekspor dan log lokal |

Label ground truth harus berasal dari log skenario operator terpisah, bukan `hardwareCondition`. Kelas resmi: NORMAL, ALIRAN_MASUK_TINGGI, TERSUMBAT. Sumbatan sebagian/total adalah variasi kelas terakhir. Sampling 5 detik hanya uji koneksi; protokol ML final belum disepakati.
