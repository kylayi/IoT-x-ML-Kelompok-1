# Deteksi Sumbatan pada Miniatur Saluran Air (UAS IoT x ML)

ESP32 membaca level air hulu/hilir (HC-SR04) dan debit masuk/keluar (YF-S201),
mengirim telemetri lewat MQTT, lalu model ML klasik memprediksi kondisi
`normal`, `aliran_tinggi`, atau `tersumbat`.

## Isi
- `IoTxML_v3_3_ambil_data.ino` - firmware ESP32 (mode ambil data, OTA, update via browser)
- `logger_sumbatan.py` - perekam dataset MQTT -> CSV dengan label
- `upload_ota.bat` - upload firmware lewat Wi-Fi (Windows)
- `data/raw/` - data primer mentah per sesi

## Persiapan
1. Salin `secrets_example.h` menjadi `secrets.h`, isi SSID, password Wi-Fi, dan password OTA.
2. Arduino IDE: pasang board ESP32 dan library **PubSubClient** (Nick O'Leary), lalu upload.
3. Laptop: `pip install paho-mqtt`, lalu
   `python logger_sumbatan.py --sesi 01 --host <IP_ESP32>`
