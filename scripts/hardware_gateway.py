"""Local read-only ESP32 gateway. Firebase writes use the hardware account, not Admin SDK."""
import argparse
import json
import time
import uuid
from pathlib import Path
import requests
from app.api_backend import config
from app.api_backend.data_validator import normalize_hardware


class HardwareFirebase:
    def __init__(self):
        self.token = None
        self.expiry = 0
        self.http = requests.Session()

    def authenticate(self):
        if self.token and time.monotonic() < self.expiry:
            return
        if not all([config.FIREBASE_API_KEY, config.HARDWARE_EMAIL, config.HARDWARE_PASSWORD]):
            raise RuntimeError('Isi FIREBASE_API_KEY, HARDWARE_EMAIL dan HARDWARE_PASSWORD di .env')
        response = self.http.post('https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword',
                                  params={'key':config.FIREBASE_API_KEY},
                                  json={'email':config.HARDWARE_EMAIL,'password':config.HARDWARE_PASSWORD,'returnSecureToken':True}, timeout=10)
        if not response.ok:
            raise RuntimeError(f'Login hardware ditolak (HTTP {response.status_code}); periksa Authentication')
        body = response.json()
        self.token = body['idToken']
        self.expiry = time.monotonic() + max(1, int(body['expiresIn'])-60)

    def patch(self, updates):
        self.authenticate()
        url = f'{config.DATABASE_URL}/devices/{config.DEVICE_ID}.json'
        response = self.http.patch(url, params={'auth':self.token}, json=updates, timeout=10)
        if not response.ok:
            if response.status_code == 401:
                self.token = None
            raise RuntimeError(f'Firebase menolak update (HTTP {response.status_code}); cek UID dan rules')


def get_reading():
    if not config.ESP32_URL:
        raise RuntimeError('Isi ESP32_URL dengan IP ESP32 di jaringan lokal')
    r = requests.get(f'{config.ESP32_URL}/api/status', timeout=3)
    r.raise_for_status()
    return normalize_hardware(r.json(), config.SESSION_ID)


def persist_local(record):
    path = config.ROOT / 'data/raw' / 'gateway-log.jsonl'
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8') as f:
        f.write(json.dumps(record, ensure_ascii=False, allow_nan=False)+'\n')


def run_once(firebase):
    try:
        data = get_reading()
    except Exception as exc:
        print(f'[ESP32 ERROR] {type(exc).__name__}: periksa IP, Wi-Fi dan JSON', flush=True)
        try:
            firebase.patch({'health/online':False,'health/lastFailureAt':int(time.time()*1000), 'health/lastError':'ESP32 tidak dapat dibaca'})
        except Exception:
            print('[FIREBASE ERROR] Status gagal dikirim', flush=True)
        return False
    key = f"{data['timestamp']}-{uuid.uuid4().hex[:12]}"
    persist_local({'recordId':key, **data})
    try:
        firebase.patch({'latest':data, f'history/{key}':data, 'health/online':True,
                        'health/lastSeen':data['timestamp'],'health/lastError':''})
    except Exception as exc:
        # No automatic replay: local records remain for manual reconciliation.
        print(f'[FIREBASE ERROR] {exc if isinstance(exc, RuntimeError) else type(exc).__name__}; catatan tetap di log lokal', flush=True)
        return False
    print(f"[OK] {key} | {data['hardwareCondition']} | Qin={data.get('inletLpm')} Qout={data.get('outletLpm')} | valid={data['sensorValid']}", flush=True)
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--once', action='store_true', help='Kirim satu snapshot untuk uji')
    args = parser.parse_args()
    if config.POLL_SECONDS < 1:
        raise SystemExit('POLL_SECONDS minimal 1')
    firebase = HardwareFirebase()
    while True:
        ok = run_once(firebase)
        if args.once:
            raise SystemExit(0 if ok else 1)
        time.sleep(config.POLL_SECONDS)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('Gateway dihentikan oleh operator')
