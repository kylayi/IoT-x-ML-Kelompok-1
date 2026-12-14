/*
  Kalibrasi sensor aliran 1/2" (YF-S201) - ESP32 DevKit V1 di breadboard
  Metode: alirkan air ke wadah ukur, hitung pulsa, masukkan volume terukur -> K (pulsa/L).

  Sambungan (sama dengan PCB v3.1):
    Sensor kabel merah  -> 5V (pin VIN ESP32 saat USB terpasang)
    Sensor kabel hitam  -> GND
    Sensor kabel kuning -> katoda (gelang) 1N5819; anoda 1N5819 -> GPIO34 (inlet) / GPIO35 (outlet)
    GPIO34 & GPIO35     -> resistor 10k ke 3V3 (pull-up; pin ini tidak punya pull-up internal)
    Opsional pompa      -> GPIO33 ke IN/PWM modul D4184 (GND bersama)

  Perintah Serial Monitor (115200 baud, akhiri Enter):
    r        mulai uji baru (nol-kan pulsa)
    s        selesai uji, tampilkan jumlah pulsa
    v1000    volume terukur dalam mL (contoh 1000 mL) -> hitung K uji ini
    p60      daya pompa 0..100 % (opsional, lewat D4184)
    k        tampilkan rata-rata K semua uji
    c        hapus semua hasil uji
*/
const int PIN_IN = 34, PIN_OUT = 35, PIN_PUMP = 33;
const int PUMP_CH = 4;
volatile uint32_t nIn = 0, nOut = 0;
void IRAM_ATTR isrIn()  { nIn++; }
void IRAM_ATTR isrOut() { nOut++; }

bool running = false; uint32_t tStart = 0, tStop = 0, pIn = 0, pOut = 0;
const int MAXR = 20; float kIn[MAXR], kOut[MAXR], qRun[MAXR]; int nRun = 0;
float K_NOMINAL = 450.0;   // datasheet YF-S201: 450 pulsa/L (f = 7,5 x Q)

void pump(int pct) {
  pct = constrain(pct, 0, 100);
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(PIN_PUMP, pct * 255 / 100);
#else
  ledcWrite(PUMP_CH, pct * 255 / 100);
#endif
  Serial.printf("# pompa %d %%\n", pct);
}

void summary() {
  if (!nRun) { Serial.println("# belum ada hasil uji"); return; }
  float sI = 0, sO = 0; int cI = 0, cO = 0;
  Serial.println("# uji | Q (L/min) | K inlet | K outlet  (pulsa/L)");
  for (int i = 0; i < nRun; i++) {
    Serial.printf("#  %2d  |  %6.2f   | %7.1f | %7.1f\n", i + 1, qRun[i], kIn[i], kOut[i]);
    if (kIn[i] > 0)  { sI += kIn[i];  cI++; }
    if (kOut[i] > 0) { sO += kOut[i]; cO++; }
  }
  if (cI) Serial.printf("# RATA-RATA inlet : K = %.1f pulsa/L  -> FLOW_K_HZ = %.3f\n", sI / cI, sI / cI / 60.0);
  if (cO) Serial.printf("# RATA-RATA outlet: K = %.1f pulsa/L  -> FLOW_K_HZ = %.3f\n", sO / cO, sO / cO / 60.0);
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_IN, INPUT); pinMode(PIN_OUT, INPUT);
  attachInterrupt(digitalPinToInterrupt(PIN_IN), isrIn, FALLING);
  attachInterrupt(digitalPinToInterrupt(PIN_OUT), isrOut, FALLING);
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttachChannel(PIN_PUMP, 1000, 8, PUMP_CH);
#else
  ledcSetup(PUMP_CH, 1000, 8); ledcAttachPin(PIN_PUMP, PUMP_CH);
#endif
  pump(0);
  Serial.println("# Kalibrasi flow sensor. Ketik r untuk mulai, s untuk berhenti, v<mL> untuk volume.");
}

void loop() {
  static uint32_t tLog = 0, lastIn = 0, lastOut = 0;
  if (Serial.available()) {
    String s = Serial.readStringUntil('\n'); s.trim(); if (!s.length()) return;
    char c = s.charAt(0); float v = s.substring(1).toFloat();
    if (c == 'r') { noInterrupts(); nIn = nOut = 0; interrupts(); running = true; tStart = millis(); Serial.println("# MULAI: alirkan air ke wadah ukur"); }
    else if (c == 's') { running = false; tStop = millis(); noInterrupts(); pIn = nIn; pOut = nOut; interrupts();
      Serial.printf("# SELESAI: %.1f s, pulsa inlet %lu, outlet %lu. Ukur air, lalu ketik v<mL>\n", (tStop - tStart) / 1000.0, (unsigned long)pIn, (unsigned long)pOut); }
    else if (c == 'v') {
      if (running || pIn + pOut == 0 || v <= 0) { Serial.println("# hentikan uji dulu (s) dan isi volume > 0"); return; }
      if (nRun >= MAXR) { Serial.println("# memori uji penuh, ketik c"); return; }
      float L = v / 1000.0, menit = (tStop - tStart) / 60000.0;
      kIn[nRun] = pIn / L; kOut[nRun] = pOut / L; qRun[nRun] = L / menit; nRun++;
      Serial.printf("# uji %d: %.3f L dalam %.2f menit (Q = %.2f L/min) -> K inlet %.1f, outlet %.1f pulsa/L\n", nRun, L, menit, L / menit, pIn / L, pOut / L);
      pIn = pOut = 0;
    }
    else if (c == 'p') pump((int)v);
    else if (c == 'k') summary();
    else if (c == 'c') { nRun = 0; Serial.println("# hasil uji dihapus"); }
  }
  if (millis() - tLog >= 1000) {
    tLog = millis(); noInterrupts(); uint32_t a = nIn, b = nOut; interrupts();
    float fIn = (a - lastIn), fOut = (b - lastOut); lastIn = a; lastOut = b;   // Hz (pulsa per 1 s)
    if (running || fIn > 0 || fOut > 0)
      Serial.printf("t=%5.1fs  inlet %6lu pulsa %5.1f Hz (~%.2f L/min) | outlet %6lu pulsa %5.1f Hz (~%.2f L/min)\n",
        running ? (millis() - tStart) / 1000.0 : 0.0, (unsigned long)a, fIn, fIn * 60 / K_NOMINAL, (unsigned long)b, fOut, fOut * 60 / K_NOMINAL);
  }
}
