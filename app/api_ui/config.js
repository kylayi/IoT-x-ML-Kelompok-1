// Only frontend settings. Do not put a service account or operator password here.
export const config = Object.freeze({
  source: 'demo',
  deviceId: 'demo-device',
  intervalMs: 5000,
  staleAfterMs: 5000,
  historyGapMs: 15000,
  historyLimit: 1000,
  // 'firebase': direct RTDB listeners; 'rest': read-only Flask GET endpoints.
  transport: 'firebase',
  backendUrl: '', // Public dashboard uses database directly; no backend probe.
  backendProbeMs: 30000,
  // Optional extra read-only REST endpoints only if the deployed backend provides them.
  restEndpoints: {predictionHistory:'', logs:''},
  paths: {
    latest: 'sumbatan/{deviceId}/terkini',
    history: 'sumbatan/{deviceId}/riwayat',
    prediction: 'sumbatan/{deviceId}/terkini',
    predictionHistory: 'sumbatan/{deviceId}/riwayat',
    health: '',
    logs: 'sumbatan/{deviceId}/kejadian',
  },
  // If Python writes one combined record, set prediction/history paths equal to
  // latest/history and map prediction fields explicitly below.
  // Empty mappings use known aliases from the old contract and the ML notebook.
  fields: {
    reading: {timestamp:'', inletLpm:'', outletLpm:'', upstreamCm:'', downstreamCm:'', pumpOn:'', floatSafe:'', hardwareMode:'', hardwareCondition:'', sensorValid:'', sessionId:'', pumpDutyPct:'', gateOpenPct:'', wifiRssi:'', uptimeSec:'', source:''},
    prediction: {timestamp:'', sourceTimestamp:'', label:'', confidence:'', modelVersion:'', source:'', probabilities:''},
    health: {timestamp:'', esp32Online:'', mqttConnected:'', inferenceOnline:''},
    log: {timestamp:'', message:'', level:''}
  },
  // Units of mapped numeric fields. Only change after verifying actual JSON.
  levelUnit: 'cm',
  measurementDescription: 'Pembacaan debit dan ketinggian air yang dilaporkan.',
  // If output stores window means instead of individual sensor readings, map fields explicitly
  // and change measurementDescription (e.g. 'Rata-rata jendela 10 sampel').
  confidenceUnit: 'fraction', // 'percent' if verified producer sends 0–100
});
