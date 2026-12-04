#include <EEPROM.h>

#include <EEPROM.h>

/* =====================================================================================
   DETEKSI SUMBATAN SALURAN — firmware utama  v1.0.5 (satu file, + mode ambil data + OTA + update via browser)
   ESP32 DevKit V1 · PCB bolong v3.3 · Arduino IDE (core ESP32 2.x atau 3.x)
   -------------------------------------------------------------------------------------
   Fungsi:
   - Ukur level air hulu & hilir (HC-SR04), debit inlet & outlet (YF-S201).
   - Bedakan "ALIRAN BESAR" (dua level naik, debit keluar ≈ debit masuk)
     dari "SUMBATAN" (hulu naik, hilir turun, debit keluar < debit masuk).
   - Pompa (PWM D4184), pintu sumbatan (servo SG90 + roda gigi), LED, buzzer.
   - Tombol tutup box: START / STOP / RESET (tahan 1 s).
   - Wi-Fi 24 jam + dashboard web (http://sumbatan.local atau IP di Serial Monitor).
   - Upload lewat Wi-Fi: Sketch > Export Compiled Binary, lalu buka http://<IP>/update (user admin, password OTA_PASS).
   Library: WiFi, WebServer, ESPmDNS, ArduinoOTA, Update (bawaan core ESP32) + PubSubClient by Nick O'Leary (install via Library Manager).
   ===================================================================================== */
#include <WiFi.h>
#include <WebServer.h>
#include <ESPmDNS.h>
#include <Update.h>       // bawaan core ESP32: upload firmware lewat browser (/update)
#include <ArduinoOTA.h>   // bawaan core ESP32: upload lewat Wi-Fi (OTA)
#include <PubSubClient.h>  // Install: PubSubClient by Nick O'Leary

// ================================ 1. PENGATURAN ======================================
// --- Wi-Fi ---
// Kredensial ada di secrets.h (TIDAK di-push ke GitHub). Salin secrets_example.h -> secrets.h lalu isi.
#include "secrets.h"                           // WIFI_SSID, WIFI_PASS, OTA_PASS
const char* HOSTNAME  = "sumbatan";            // -> http://sumbatan.local

// --- MQTT EMQX Public Broker ---
const char* MQTT_HOST = "broker.emqx.io";
const uint16_t MQTT_PORT = 1883;  // TCP tanpa TLS
WiFiClient mqttNet;
PubSubClient mqttClient(mqttNet);

String mqttClientId;
String mqttTopic;
uint32_t tMqttReconnect = 0;
uint32_t tMqttPublish = 0;


// --- hasil kalibrasi flow sensor (dari kalibrasi_flow.ino, perintah k) ---
float FLOW_K_HZ_IN  = 7.5;                     // Hz per (L/min) sensor inlet  (nominal 450 pulsa/L / 60)
float FLOW_K_HZ_OUT = 7.5;                     // Hz per (L/min) sensor outlet

// --- geometri ultrasonik ---
// Jarak muka transduser ke DASAR DALAM akuarium (ukur sendiri dgn penggaris, cm).
// Level air = TINGGI_SENSOR - jarak terukur.
<<<<<<< HEAD:IoTxML_v3_3_ambil_data.ino
float TINGGI_SENSOR_HULU_MM  = 90.0;
float TINGGI_SENSOR_HILIR_MM = 90.0;
=======
float TINGGI_SENSOR_HULU_CM  = 12.1;
float TINGGI_SENSOR_HILIR_CM = 11.6;
>>>>>>> 1a3f61a78ef66635483882a51f64ca0758a9f381:IoTxML_v3_3_ambil_data/IoTxML_v3_3_ambil_data.ino

// --- ambang deteksi (sesuaikan saat uji) ---
float DL_SUMBAT_CM      = 2.0;   // selisih level hulu - hilir (cm) yang dianggap tidak wajar
float RASIO_Q_SUMBAT    = 0.70;   // Q_out / Q_in di bawah ini -> aliran tertahan
float Q_MIN_LPM         = 0.8;    // di bawah ini debit dianggap 0 (YF-S201 tidak akurat < 1 L/min)
float LEVEL_BESAR_CM    = 5.5;   // dua level (cm) di atas ini & selisih kecil -> ALIRAN BESAR
float LEVEL_MAKS_CM     = 8.5;  // batas aman akuarium (tinggi 12 cm): pompa dimatikan paksa
uint32_t KONFIRMASI_MS  = 3000;   // kondisi sumbatan harus bertahan selama ini
bool POMPA_MATI_SAAT_SUMBATAN = true;
// MODE AMBIL DATA: true = deteksi sumbatan berbasis aturan DIMATIKAN agar pompa tidak mati saat
// merekam kelas 'tersumbat'. Pengaman LUAP tetap aktif. Set false untuk demo/pakai normal.
// Bisa diubah tanpa upload ulang: perintah data=1 / data=0 (Serial atau /api/cmd).
bool MODE_AMBIL_DATA = true;

// --- pompa ---
uint8_t PUMP_DUTY_AUTO = 180;     // 0..255 duty saat AUTO (atur dari dashboard juga)

// --- pintu sumbatan (servo + roda gigi 40:20) ---
// Sudut servo: 10° = pintu turun penuh (tersumbat total), 160° = pintu naik penuh (celah 117,8 mm)
const int SERVO_DEG_TUTUP = 10, SERVO_DEG_BUKA = 160;
const int SERVO_US_0 = 500, SERVO_US_180 = 2400;  // lebar pulsa SG90 di 0° dan 180° (cek servo-mu)

// ================================ 2. PIN (PCB v3.3, JANGAN DIUBAH) ===================
const uint8_t PIN_FLOW_IN = 34, PIN_FLOW_OUT = 35;          // YF-S201 (lewat dioda + pull-up 10k ke 3V3)
const uint8_t PIN_PUMP = 33;                                 // PWM -> D4184
const uint8_t PIN_TRIG_HILIR = 26, PIN_ECHO_HILIR = 25;      // HC-SR04 hilir (J5)
const uint8_t PIN_TRIG_HULU  = 17, PIN_ECHO_HULU  = 16;      // HC-SR04 hulu  (J8)
const uint8_t PIN_SERVO = 18;                                // SG90 (J7)
const uint8_t PIN_LED_R = 27, PIN_LED_Y = 14, PIN_LED_G = 13;
const uint8_t PIN_BUZZER = 4;                                // basis Q1 (aktif HIGH)
const uint8_t PIN_BTN_START = 32, PIN_BTN_STOP = 21, PIN_BTN_RESET = 19;   // J9, J10, J11 (aktif LOW)

// ================================ 3. PWM (core 2.x & 3.x) ============================
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  #define PWM_ATTACH(pin, ch, f, bits) ledcAttach(pin, f, bits)
  #define PWM_WRITE(pin, ch, duty)     ledcWrite(pin, duty)
#else
  #define PWM_ATTACH(pin, ch, f, bits) do { ledcSetup(ch, f, bits); ledcAttachPin(pin, ch); } while (0)
  #define PWM_WRITE(pin, ch, duty)     ledcWrite(ch, duty)
#endif
const uint8_t CH_PUMP = 4, CH_SERVO = 5;

// ================================ 4. VARIABEL ========================================
// TIPE DATA di atas semua fungsi (Arduino IDE menyisipkan prototipe otomatis sebelum fungsi pertama)
enum class Mode : uint8_t { IDLE, AUTO, STOPPED, ALARM };
struct Tombol { uint8_t pin; bool stabil, mentah, event; uint32_t tUbah, tTekan; };
enum class Kondisi : uint8_t { STANDBY, NORMAL, ALIRAN_BESAR, SUMBATAN, LUAP };
Mode mode = Mode::IDLE;
Kondisi kondisi = Kondisi::STANDBY;
const char* namaMode(Mode m) { switch (m) { case Mode::IDLE: return "IDLE"; case Mode::AUTO: return "AUTO"; case Mode::STOPPED: return "STOP"; default: return "ALARM"; } }
const char* namaKondisi(Kondisi k) { switch (k) { case Kondisi::STANDBY: return "STANDBY"; case Kondisi::NORMAL: return "NORMAL"; case Kondisi::ALIRAN_BESAR: return "ALIRAN BESAR"; case Kondisi::SUMBATAN: return "SUMBATAN"; default: return "LUAP"; } }

volatile uint32_t pulsIn = 0, pulsOut = 0;
float qIn = 0, qOut = 0;                 // L/min
float levelHulu = NAN, levelHilir = NAN; // cm (NAN = sensor tidak terbaca)
uint8_t pumpDuty = 0;
int gateBukaPct = 100;                   // 0 = tersumbat total, 100 = terbuka penuh
uint32_t tSumbatMulai = 0;
double literIn = 0, literOut = 0;

void IRAM_ATTR isrFlowIn()  { pulsIn++; }
void IRAM_ATTR isrFlowOut() { pulsOut++; }

// ================================ 5. AKTUATOR =========================================
void pompaSet(uint8_t duty) { pumpDuty = duty; PWM_WRITE(PIN_PUMP, CH_PUMP, duty); }
void pintuSet(int pct) {                 // 0..100 % bukaan
  gateBukaPct = constrain(pct, 0, 100);
  float deg = SERVO_DEG_TUTUP + (SERVO_DEG_BUKA - SERVO_DEG_TUTUP) * gateBukaPct / 100.0f;
  float us = SERVO_US_0 + (SERVO_US_180 - SERVO_US_0) * deg / 180.0f;
  PWM_WRITE(PIN_SERVO, CH_SERVO, (uint32_t)(us * 65535.0f / 20000.0f));   // 50 Hz, 16 bit
}

// ================================ 6. SENSOR ===========================================
float bacaJarakCm(uint8_t trig, uint8_t echo) {
  digitalWrite(trig, LOW);  delayMicroseconds(3);
  digitalWrite(trig, HIGH); delayMicroseconds(10);
  digitalWrite(trig, LOW);
  unsigned long us = pulseIn(echo, HIGH, 12000UL);        // maks ±2 m; blok maks 12 ms
  if (us == 0) return NAN;
  return us * 0.01715f;                                   // (343 m/s / 2) dalam cm/µs
}
float median5(float* v) {                                 // median 5 data, abaikan NAN
  float a[5]; int n = 0;
  for (int i = 0; i < 5; i++) if (!isnan(v[i])) a[n++] = v[i];
  if (n == 0) return NAN;
  for (int i = 1; i < n; i++) { float x = a[i]; int j = i - 1; while (j >= 0 && a[j] > x) { a[j + 1] = a[j]; j--; } a[j + 1] = x; }
  return a[n / 2];
}
float bufHu[5] = {NAN, NAN, NAN, NAN, NAN}, bufHi[5] = {NAN, NAN, NAN, NAN, NAN}; uint8_t iBuf = 0;
void updateUltrasonik() {                                 // dipanggil tiap 60 ms, bergantian
  static bool giliranHulu = true;
  if (giliranHulu) { float d = bacaJarakCm(PIN_TRIG_HULU, PIN_ECHO_HULU);  bufHu[iBuf] = isnan(d) ? NAN : TINGGI_SENSOR_HULU_CM - d; }
  else             { float d = bacaJarakCm(PIN_TRIG_HILIR, PIN_ECHO_HILIR); bufHi[iBuf] = isnan(d) ? NAN : TINGGI_SENSOR_HILIR_CM - d; iBuf = (iBuf + 1) % 5; }
  giliranHulu = !giliranHulu;
  levelHulu = median5(bufHu); levelHilir = median5(bufHi);
}
void updateFlow(uint32_t dtMs) {                          // dipanggil tiap 1000 ms
  noInterrupts(); uint32_t a = pulsIn, b = pulsOut; pulsIn = pulsOut = 0; interrupts();
  float hzA = a * 1000.0f / dtMs, hzB = b * 1000.0f / dtMs;
  qIn = hzA / FLOW_K_HZ_IN; qOut = hzB / FLOW_K_HZ_OUT;
  literIn += qIn * dtMs / 60000.0; literOut += qOut * dtMs / 60000.0;
}

// ================================ 7. LOGIKA DETEKSI ==================================
void evaluasi(uint32_t now) {
  bool levelOk = !isnan(levelHulu) && !isnan(levelHilir);
  if (levelOk && (levelHulu > LEVEL_MAKS_CM || levelHilir > LEVEL_MAKS_CM)) {   // pengaman luap: selalu aktif
    kondisi = Kondisi::LUAP;
    if (pumpDuty) pompaSet(0);
    if (mode == Mode::AUTO) { mode = Mode::ALARM; Serial.println(F("[ALARM] level melewati batas -> pompa mati")); }
    return;
  }
  if (mode != Mode::AUTO) { if (mode != Mode::ALARM) kondisi = Kondisi::STANDBY; tSumbatMulai = 0; return; }
  if (MODE_AMBIL_DATA) { kondisi = Kondisi::NORMAL; tSumbatMulai = 0; return; }   // rekam dataset: tanpa alarm aturan
  if (!levelOk || qIn < Q_MIN_LPM) { kondisi = Kondisi::NORMAL; tSumbatMulai = 0; return; }   // data belum cukup
  float dL = levelHulu - levelHilir;
  float rasio = qOut / qIn;
  bool tandaSumbat = (dL > DL_SUMBAT_CM) && (rasio < RASIO_Q_SUMBAT);
  if (tandaSumbat) {
    if (tSumbatMulai == 0) tSumbatMulai = now;
    if (now - tSumbatMulai >= KONFIRMASI_MS) {
      kondisi = Kondisi::SUMBATAN; mode = Mode::ALARM;
      if (POMPA_MATI_SAAT_SUMBATAN) pompaSet(0);
      Serial.printf("[ALARM] SUMBATAN: dL=%.1f cm, Qout/Qin=%.2f\n", dL, rasio);
    }
    return;
  }
  tSumbatMulai = 0;
  kondisi = (levelHulu > LEVEL_BESAR_CM && levelHilir > LEVEL_BESAR_CM - DL_SUMBAT_CM) ? Kondisi::ALIRAN_BESAR : Kondisi::NORMAL;
}

// ================================ 8. TOMBOL (debounce non-blocking) ==================
Tombol bStart{PIN_BTN_START}, bStop{PIN_BTN_STOP}, bReset{PIN_BTN_RESET};
void tombolBegin(Tombol& b) { pinMode(b.pin, INPUT_PULLUP); b.mentah = b.stabil = digitalRead(b.pin) == LOW; b.event = false; b.tUbah = b.tTekan = millis(); }
void tombolUpdate(Tombol& b, uint32_t now) {
  bool r = digitalRead(b.pin) == LOW;
  if (r != b.mentah) { b.mentah = r; b.tUbah = now; }
  if (r != b.stabil && now - b.tUbah >= 30) { b.stabil = r; if (r) { b.event = true; b.tTekan = now; } }
}
bool tombolDitekan(Tombol& b) { bool e = b.event; b.event = false; return e; }

// perintah (dipakai tombol, web, dan Serial)
void cmdStart() {
  if (mode == Mode::IDLE) { mode = Mode::AUTO; pompaSet(PUMP_DUTY_AUTO); Serial.println(F("[CMD] START -> AUTO")); }
  else Serial.printf("[CMD] START ditolak (mode %s; tekan RESET dulu)\n", namaMode(mode));
}
void cmdStop() { pompaSet(0); pintuSet(100); mode = Mode::STOPPED; kondisi = Kondisi::STANDBY; Serial.println(F("[CMD] STOP -> pompa mati, pintu dibuka")); }
bool kondisiAman() { return isnan(levelHulu) || levelHulu < LEVEL_BESAR_CM; }
void cmdReset() {
  if ((mode == Mode::STOPPED || mode == Mode::ALARM) && kondisiAman()) {
    mode = Mode::IDLE; kondisi = Kondisi::STANDBY; tSumbatMulai = 0; Serial.println(F("[CMD] RESET -> IDLE"));
  } else Serial.println(F("[CMD] RESET ditolak (level hulu masih tinggi / sudah IDLE)"));
}
void layaniTombol(uint32_t now) {
  static bool resetLatch = false;
  tombolUpdate(bStart, now); tombolUpdate(bStop, now); tombolUpdate(bReset, now);
  if (tombolDitekan(bStop)) cmdStop();                    // STOP prioritas
  else if (tombolDitekan(bStart)) cmdStart();
  tombolDitekan(bReset);
  if (bReset.stabil && now - bReset.tTekan >= 1000 && !resetLatch) { resetLatch = true; cmdReset(); }
  if (!bReset.stabil) resetLatch = false;
}

// ================================ 9. LED & BUZZER =====================================
void updateIndikator(uint32_t now) {
  bool kedip = (now / 400) % 2;
  bool alarm = (mode == Mode::ALARM);
  digitalWrite(PIN_LED_R, alarm ? kedip : LOW);
  digitalWrite(PIN_LED_Y, kondisi == Kondisi::ALIRAN_BESAR || mode == Mode::STOPPED || (mode == Mode::IDLE && kedip && WiFi.status() != WL_CONNECTED));
  digitalWrite(PIN_LED_G, mode == Mode::AUTO && kondisi != Kondisi::ALIRAN_BESAR);
  digitalWrite(PIN_BUZZER, alarm && (now % 1000) < 150);  // bip pendek tiap 1 s saat alarm
}

// ================================ 10. WI-FI 24 JAM ===================================
WebServer server(80);
uint32_t tWifiPutus = 0, tWifiCek = 0;
void onWifi(WiFiEvent_t e) {
  if (e == ARDUINO_EVENT_WIFI_STA_DISCONNECTED && tWifiPutus == 0) tWifiPutus = millis();
  if (e == ARDUINO_EVENT_WIFI_STA_GOT_IP) { tWifiPutus = 0; Serial.print(F("[WIFI] IP: ")); Serial.println(WiFi.localIP()); }
}
void wifiBegin() {
  WiFi.persistent(false);
  WiFi.setHostname(HOSTNAME);            // sebelum WiFi.mode() agar nama host terpakai
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);                  // modem-sleep mati: respons stabil 24 jam
  WiFi.setAutoReconnect(true);
  WiFi.onEvent(onWifi);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
}
void wifiJaga(uint32_t now) {            // non-blocking; paksa sambung ulang bila putus > 20 s
  if (now - tWifiCek < 2000) return;
  tWifiCek = now;
  if (WiFi.status() != WL_CONNECTED && tWifiPutus && now - tWifiPutus > 20000) {
    Serial.println(F("[WIFI] sambung ulang..."));
    WiFi.disconnect(false); WiFi.begin(WIFI_SSID, WIFI_PASS); tWifiPutus = now;
  }
}

// Halaman dashboard web: string C biasa (bukan raw string) agar aman diproses Arduino IDE
const char HALAMAN[] PROGMEM =
  "<!doctype html><html><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">\n"
  "<title>Deteksi Sumbatan</title><style>\n"
  "body{font-family:system-ui,sans-serif;margin:0;background:#eef2f6;color:#1d2733}main{max-width:720px;margin:auto;padding:14px}\n"
  "h1{font-size:20px;margin:6px 0 12px}.g{display:grid;grid-template-columns:1fr 1fr;gap:10px}\n"
  ".c{background:#fff;border-radius:10px;padding:12px;box-shadow:0 1px 3px #0002}.v{font-size:26px;font-weight:700}.l{font-size:12px;color:#667}\n"
  "#st{font-size:22px;font-weight:800;padding:12px;border-radius:10px;text-align:center;color:#fff;background:#888;margin-bottom:10px}\n"
  "button{font-size:16px;font-weight:700;border:0;border-radius:8px;padding:12px;color:#fff;width:100%}\n"
  ".b3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;margin:10px 0}input[type=range]{width:100%}\n"
  "</style></head><body><main><h1>Deteksi Sumbatan Saluran</h1><div id=\"st\">memuat…</div>\n"
  "<div class=\"g\"><div class=\"c\"><div class=\"l\">Level hulu</div><div class=\"v\" id=\"lh\">-</div></div><div class=\"c\"><div class=\"l\">Level hilir</div><div class=\"v\" id=\"li\">-</div></div>\n"
  "<div class=\"c\"><div class=\"l\">Debit masuk</div><div class=\"v\" id=\"qi\">-</div></div><div class=\"c\"><div class=\"l\">Debit keluar</div><div class=\"v\" id=\"qo\">-</div></div></div>\n"
  "<div class=\"b3\"><button style=\"background:#1fa64a\" onclick=\"c('start')\">START</button><button style=\"background:#d62020\" onclick=\"c('stop')\">STOP</button><button style=\"background:#d9a400\" onclick=\"c('reset')\">RESET</button></div>\n"
  "<div class=\"c\"><div class=\"l\">Pompa: <b id=\"pv\">-</b> %</div><input type=\"range\" min=\"0\" max=\"100\" id=\"pump\" onchange=\"c('pump='+this.value)\">\n"
  "<div class=\"l\" style=\"margin-top:10px\">Pintu sumbatan (bukaan): <b id=\"gv\">-</b> %</div><input type=\"range\" min=\"0\" max=\"100\" id=\"gate\" onchange=\"c('gate='+this.value)\"></div>\n"
  "<p class=\"l\" id=\"info\"></p></main><script>\n"
  "const col={'NORMAL':'#1fa64a','ALIRAN BESAR':'#d9a400','SUMBATAN':'#d62020','LUAP':'#8b0000','STANDBY':'#6b7785'};\n"
  "function c(x){fetch('/api/cmd?c='+x).then(r=>r.text()).then(t=>{document.getElementById('info').textContent=t;u()})}\n"
  "function f(v,s){return v===null?'—':v.toFixed(s)}\n"
  "function u(){fetch('/api/status').then(r=>r.json()).then(d=>{const s=document.getElementById('st');s.textContent=d.mode+' · '+d.kondisi;s.style.background=col[d.kondisi]||'#888';\n"
  "lh.textContent=f(d.level_hulu,0)+' cm';li.textContent=f(d.level_hilir,0)+' cm';qi.textContent=f(d.q_in,2)+' L/min';qo.textContent=f(d.q_out,2)+' L/min';\n"
  "pv.textContent=d.pompa_pct;gv.textContent=d.pintu_pct;info.textContent='RSSI '+d.rssi+' dBm · uptime '+Math.floor(d.uptime_s/60)+' menit · total masuk '+d.liter_in.toFixed(1)+' L'}).catch(()=>{})}\n"
  "setInterval(u,1000);u();</script></body></html>";


String jsonNum(float v, int d) { return isnan(v) ? String("null") : String(v, d); }
void apiStatus() {
  String j = "{";
  j += "\"mode\":\"" + String(namaMode(mode)) + "\",\"kondisi\":\"" + String(namaKondisi(kondisi)) + "\"";
  j += ",\"level_hulu\":" + jsonNum(levelHulu, 1) + ",\"level_hilir\":" + jsonNum(levelHilir, 1);
  j += ",\"q_in\":" + String(qIn, 2) + ",\"q_out\":" + String(qOut, 2);
  j += ",\"liter_in\":" + String(literIn, 2) + ",\"liter_out\":" + String(literOut, 2);
  j += ",\"pompa_pct\":" + String(pumpDuty * 100 / 255) + ",\"pintu_pct\":" + String(gateBukaPct);
  j += ",\"rssi\":" + String(WiFi.RSSI()) + ",\"uptime_s\":" + String(millis() / 1000) + "}";
  server.send(200, "application/json", j);
}
String jalankanPerintah(String c) {
  c.trim(); c.toLowerCase();
  if (c == "start") { cmdStart(); return String("mode ") + namaMode(mode); }
  if (c == "stop")  { cmdStop();  return "STOP: pompa mati, pintu dibuka"; }
  if (c == "reset") { cmdReset(); return String("mode ") + namaMode(mode); }
  if (c.startsWith("pump=")) {
    int p = constrain(c.substring(5).toInt(), 0, 100);
    PUMP_DUTY_AUTO = p * 255 / 100;
    if (mode == Mode::AUTO) pompaSet(PUMP_DUTY_AUTO);
    return "pompa AUTO " + String(p) + " %";
  }
  if (c.startsWith("data=")) { MODE_AMBIL_DATA = c.substring(5).toInt() != 0; return String("mode ambil data ") + (MODE_AMBIL_DATA ? "ON" : "OFF"); }
  if (c.startsWith("gate=")) { pintuSet(c.substring(5).toInt()); return "pintu " + String(gateBukaPct) + " %"; }
  return "perintah tidak dikenal";
}
// ---- upload firmware lewat browser: http://<IP>/update ----
const char HALAMAN_UPDATE[] PROGMEM =
  "<!doctype html><html><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
  "<title>Update Firmware</title></head><body style=\"font-family:sans-serif;max-width:480px;margin:30px auto\">"
  "<h2>Update Firmware ESP32</h2><p>Pilih file <b>IoTxML_v3_3_ambil_data.ino.bin</b> (folder build). Pompa akan dimatikan selama update.</p>"
  "<form method=\"POST\" action=\"/update\" enctype=\"multipart/form-data\">"
  "<input type=\"file\" name=\"fw\" accept=\".bin\"> <button>Upload</button></form>"
  "<p style=\"color:#667\">Tunggu sampai muncul tulisan OK (sekitar 20-40 detik).</p></body></html>";
bool updateIzin = false;
void webUpdateBegin() {
  server.on("/update", HTTP_GET, []() {
    if (!server.authenticate("admin", OTA_PASS)) return server.requestAuthentication();
    server.send_P(200, "text/html", HALAMAN_UPDATE);
  });
  server.on("/update", HTTP_POST, []() {      // dipanggil setelah upload selesai
    if (!updateIzin) return server.requestAuthentication();
    bool ok = !Update.hasError();
    server.sendHeader("Connection", "close");
    server.send(200, "text/plain", ok ? "OK - update berhasil, ESP32 restart..." : String("GAGAL: ") + Update.errorString());
    Serial.println(ok ? F("[WEB-OTA] berhasil, restart") : F("[WEB-OTA] gagal"));
    if (ok) { delay(500); ESP.restart(); }
  }, []() {                                      // dipanggil per potongan file
    HTTPUpload& u = server.upload();
    if (u.status == UPLOAD_FILE_START) {
      updateIzin = server.authenticate("admin", OTA_PASS);
      if (!updateIzin) return;
      pompaSet(0); pintuSet(100); mode = Mode::STOPPED; kondisi = Kondisi::STANDBY;   // keselamatan
      mqttClient.disconnect();
      Serial.printf("[WEB-OTA] mulai: %s -> pompa mati\n", u.filename.c_str());
      if (!Update.begin(UPDATE_SIZE_UNKNOWN)) Update.printError(Serial);
    } else if (!updateIzin) {
      return;
    } else if (u.status == UPLOAD_FILE_WRITE) {
      if (Update.write(u.buf, u.currentSize) != u.currentSize) Update.printError(Serial);
      digitalWrite(PIN_LED_Y, (u.totalSize / 8192) % 2);
    } else if (u.status == UPLOAD_FILE_END) {
      if (Update.end(true)) Serial.printf("[WEB-OTA] diterima %u byte\n", u.totalSize);
      else Update.printError(Serial);
    } else if (u.status == UPLOAD_FILE_ABORTED) {
      Update.abort(); Serial.println(F("[WEB-OTA] dibatalkan"));
    }
  });
}

void webBegin() {
  server.on("/", []() { server.send_P(200, "text/html", HALAMAN); });
  server.on("/api/status", apiStatus);
  server.on("/api/cmd", []() { server.send(200, "text/plain", jalankanPerintah(server.arg("c"))); });
  webUpdateBegin();
  server.onNotFound([]() { server.send(404, "text/plain", "tidak ada"); });
  server.begin();
}

// ================================ 10A. OTA (upload lewat Wi-Fi) ======================
bool otaSiap = false;
void otaJaga() {                       // mulai OTA sekali setelah Wi-Fi tersambung, lalu layani
  if (!otaSiap) {
    if (WiFi.status() != WL_CONNECTED) return;
    ArduinoOTA.setHostname(HOSTNAME);
    ArduinoOTA.setPassword(OTA_PASS);
    ArduinoOTA.onStart([]() {           // keselamatan: pompa mati & pintu dibuka selama update
      pompaSet(0); pintuSet(100); mode = Mode::STOPPED; kondisi = Kondisi::STANDBY;
      mqttClient.disconnect();
      Serial.println(F("[OTA] mulai update -> pompa mati"));
    });
    ArduinoOTA.onProgress([](unsigned int a, unsigned int b) { digitalWrite(PIN_LED_Y, (a / 8192) % 2); });
    ArduinoOTA.onEnd([]() { Serial.println(F("[OTA] selesai, restart...")); });
    ArduinoOTA.onError([](ota_error_t e) { Serial.printf("[OTA] gagal, kode %u\n", e); });
    ArduinoOTA.begin();                 // juga menyalakan mDNS -> sumbatan.local
    MDNS.addService("http", "tcp", 80);
    otaSiap = true;
    Serial.print(F("[OTA] siap. Update lewat browser: http://")); Serial.print(WiFi.localIP()); Serial.println(F("/update"));
  }
  ArduinoOTA.handle();
}


// ================================ 10B. MQTT ===========================================
void mqttBegin() {
  mqttClient.setServer(MQTT_HOST, MQTT_PORT);
  mqttClient.setKeepAlive(30);
  mqttClient.setSocketTimeout(3);
  mqttClient.setBufferSize(512);

  // Client ID dan topic unik dari MAC ESP32 agar tidak mudah bertabrakan di broker publik.
  uint64_t chipId = ESP.getEfuseMac();
  char suffix[9];
  snprintf(suffix, sizeof(suffix), "%08X", (uint32_t)(chipId & 0xFFFFFFFF));

  mqttClientId = String("IoTxML_") + suffix;
  mqttTopic = String("iotxml/sumbatan/") + suffix + "/telemetry";

  Serial.println(F("[MQTT] Konfigurasi siap"));
  Serial.print(F("[MQTT] Broker: ")); Serial.println(MQTT_HOST);
  Serial.print(F("[MQTT] Port: ")); Serial.println(MQTT_PORT);
  Serial.print(F("[MQTT] Client ID: ")); Serial.println(mqttClientId);
  Serial.print(F("[MQTT] Publish topic: ")); Serial.println(mqttTopic);
}

void mqttJaga(uint32_t now) {
  if (WiFi.status() != WL_CONNECTED) return;

  if (!mqttClient.connected() && now - tMqttReconnect >= 5000) {
    tMqttReconnect = now;
    Serial.print(F("[MQTT] Menghubungkan ke broker.emqx.io... "));

    if (mqttClient.connect(mqttClientId.c_str())) {
      Serial.println(F("BERHASIL"));
      tMqttPublish = 0;  // kirim data segera setelah koneksi berhasil
    } else {
      Serial.print(F("GAGAL, state="));
      Serial.println(mqttClient.state());
    }
  }

  if (mqttClient.connected()) {
    mqttClient.loop();
  }
}

void mqttPublishTelemetry(uint32_t now) {
  if (!mqttClient.connected()) return;
  if (now - tMqttPublish < 1000) return;

  tMqttPublish = now;

  String payload = "{";
  payload += "\"device\":\"IoTxML\",";
  payload += "\"mode\":\"" + String(namaMode(mode)) + "\",";
  payload += "\"kondisi\":\"" + String(namaKondisi(kondisi)) + "\",";
  payload += "\"level_hulu_cm\":" + jsonNum(levelHulu, 1) + ",";
  payload += "\"level_hilir_cm\":" + jsonNum(levelHilir, 1) + ",";
  payload += "\"flow_in_lpm\":" + String(qIn, 2) + ",";
  payload += "\"flow_out_lpm\":" + String(qOut, 2) + ",";
  payload += "\"liter_in\":" + String(literIn, 2) + ",";
  payload += "\"liter_out\":" + String(literOut, 2) + ",";
  payload += "\"pump_pct\":" + String(pumpDuty * 100 / 255) + ",";
  payload += "\"gate_pct\":" + String(gateBukaPct) + ",";
  payload += "\"ambil_data\":" + String(MODE_AMBIL_DATA ? 1 : 0) + ",";
  payload += "\"wifi_rssi\":" + String(WiFi.RSSI()) + ",";
  payload += "\"uptime_s\":" + String(now / 1000);
  payload += "}";

  bool sent = mqttClient.publish(mqttTopic.c_str(), payload.c_str());
  if (sent) {
    Serial.println(F("[MQTT] Telemetry terkirim"));
  } else {
    Serial.println(F("[MQTT] Publish gagal"));
  }
}

// ================================ 11. SETUP & LOOP ===================================
void setup() {
  Serial.begin(115200);
  pinMode(PIN_LED_R, OUTPUT); pinMode(PIN_LED_Y, OUTPUT); pinMode(PIN_LED_G, OUTPUT); pinMode(PIN_BUZZER, OUTPUT);
  pinMode(PIN_TRIG_HULU, OUTPUT); pinMode(PIN_TRIG_HILIR, OUTPUT); pinMode(PIN_ECHO_HULU, INPUT); pinMode(PIN_ECHO_HILIR, INPUT);
  pinMode(PIN_FLOW_IN, INPUT); pinMode(PIN_FLOW_OUT, INPUT);          // GPIO34/35: pull-up eksternal 10k di PCB
  attachInterrupt(digitalPinToInterrupt(PIN_FLOW_IN), isrFlowIn, FALLING);
  attachInterrupt(digitalPinToInterrupt(PIN_FLOW_OUT), isrFlowOut, FALLING);
  PWM_ATTACH(PIN_PUMP, CH_PUMP, 1000, 8);   pompaSet(0);
  PWM_ATTACH(PIN_SERVO, CH_SERVO, 50, 16);  pintuSet(100);
  tombolBegin(bStart); tombolBegin(bStop); tombolBegin(bReset);
  wifiBegin(); webBegin(); mqttBegin();
  Serial.println(F("\n=== Deteksi Sumbatan v1.0.5 ===  perintah Serial: start | stop | reset | pump=0..100 | gate=0..100 | data=0/1"));
}

void loop() {
  uint32_t now = millis();
  static uint32_t tBtn = 0, tUs = 0, tFlow = 0, tLog = 0;
  if (now - tBtn >= 5)   { tBtn = now;  layaniTombol(now); }
  if (now - tUs >= 60)   { tUs = now;   updateUltrasonik(); }
  if (now - tFlow >= 1000) { updateFlow(now - tFlow); tFlow = now; evaluasi(now); }
  updateIndikator(now);
  server.handleClient();
  otaJaga();
  wifiJaga(now);
  mqttJaga(now);
  mqttPublishTelemetry(now);
  if (Serial.available()) { String s = Serial.readStringUntil('\n'); Serial.println(jalankanPerintah(s)); }
  if (now - tLog >= 1000) {
    tLog = now;
    Serial.printf("%s | %-12s | hulu %5.1f cm  hilir %5.1f cm | Qin %4.2f  Qout %4.2f L/min | pompa %3u%% pintu %3d%% | WiFi %s\n",
      namaMode(mode), namaKondisi(kondisi), levelHulu, levelHilir, qIn, qOut, pumpDuty * 100 / 255, gateBukaPct,
      WiFi.status() == WL_CONNECTED ? "OK" : "--");
  }
  delay(1);                              // beri waktu task lain; tidak mengganggu pembacaan
}