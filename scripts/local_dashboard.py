"""AquaFlow: bridge from the deployed dashboard to one ESP32 on a trusted LAN.
Run only on the operator's laptop. No external dependencies; never deploy this
server or forward its port. A temporary terminal token is required for all API
calls. Default is read-only. Control is not a replacement for physical safety.
"""
import argparse
import http.client
import ipaddress
import json
import math
import secrets
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from urllib.parse import urlencode

ORIGIN = ''
PORT = 4173
LAN = tuple(ipaddress.ip_network(x) for x in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))
# Firmware v1.1.0 / PCB v3.3 reports levels in cm, NOT mm.
# Conservative software gate; firmware overflow threshold is >8.5 cm.
CONTRACT = "v3.3-cm"
SAFE_CM = 7.0
RESET_HULU_CM = 5.5


def private_ip(value):
    try:
        addr = ipaddress.IPv4Address(value)
        if any(addr in net for net in LAN):
            return str(addr)
    except ValueError:
        pass
    raise argparse.ArgumentTypeError('Gunakan IPv4 privat ESP32.')


def command_string(body):
    if not isinstance(body, dict):
        raise ValueError('Perintah tidak valid')
    action = body.get('action')
    if action in ('start', 'stop', 'reset') and set(body) == {'action'}:
        return action
    if action in ('pump', 'gate') and set(body) == {'action', 'value'}:
        value = body['value']
        if type(value) is int and 0 <= value <= 100:
            return f'{action}={value}'
    raise ValueError('Perintah tidak valid')


def device_get(ip, path):
    # Fixed configured IP/port, no redirection, no proxy, no command retry.
    conn = http.client.HTTPConnection(ip, 80, timeout=3)
    try:
        conn.request('GET', path, headers={'Connection': 'close'})
        res = conn.getresponse()
        data = res.read(16385)
        if res.status != 200 or len(data) > 16384:
            raise OSError('Respons ESP32 tidak valid')
        return data
    finally:
        conn.close()


def status(ip):
    d = json.loads(device_get(ip, '/api/status'))
    if not isinstance(d, dict) or d.get('mode') not in ('IDLE', 'AUTO', 'STOP', 'ALARM'):
        raise ValueError('Kontrak firmware tidak sesuai')
    required = ('level_hulu', 'level_hilir', 'pompa_pct', 'pintu_pct', 'q_in', 'q_out')
    if not all(k in d for k in required):
        raise ValueError('Field status firmware tidak lengkap')
    out = {'mode': d['mode'], 'kondisi': str(d.get('kondisi', ''))[:80]}
    for k in required:
        v = d[k]
        out[k] = v if type(v) in (float, int) and math.isfinite(v) else None
    for k in ('pompa_pct', 'pintu_pct'):
        if out[k] is None or not 0 <= out[k] <= 100:
            raise ValueError('Persentase aktuator tidak valid')
    return out


def safe_levels(d):
    return all(type(d.get(k)) in (float, int) and math.isfinite(d[k]) and 0 <= d[k] < SAFE_CM
               for k in ('level_hulu', 'level_hilir')) and d.get('kondisi') != 'LUAP'


def guard(command, d):
    if command == 'stop':
        return
    # Setting PWM to zero in AUTO is allowed even when levels are invalid.
    if command == 'pump=0' and d['mode'] in ('IDLE', 'AUTO'):
        return
    if not safe_levels(d):
        raise ValueError('Level tidak valid atau mencapai batas konservatif 7 cm. Gunakan STOP fisik bila perlu.')
    mode = d['mode']
    if command == 'start' and mode != 'IDLE':
        raise ValueError('START hanya diizinkan pada mode IDLE.')
    if command == 'reset':
        if mode not in ('STOP', 'ALARM'):
            raise ValueError('RESET hanya diizinkan dari STOP atau ALARM.')
        if d['level_hulu'] >= RESET_HULU_CM:
            raise ValueError('RESET ditolak: level hulu harus di bawah 5,5 cm.')
    if command.startswith(('pump=', 'gate=')) and mode not in ('IDLE', 'AUTO'):
        raise ValueError('Setelan aktuator dikunci saat STOP atau ALARM.')


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, *_):
        pass  # Never log the token, request payload, or device IP.

    def valid_origin(self):
        return (self.headers.get('Host') == self.server.expected_host
                and self.headers.get('Origin') == ORIGIN)

    def common_headers(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Vary', 'Origin')
        if self.valid_origin():
            self.send_header('Access-Control-Allow-Origin', ORIGIN)

    def reply(self, code, obj):
        raw = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode('utf-8')
        self.send_response(code)
        self.common_headers()
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self):
        # Preflight grants transport only, never authenticates an API call.
        headers = {x.strip().lower() for x in self.headers.get('Access-Control-Request-Headers', '').split(',') if x.strip()}
        if (not self.valid_origin() or self.path not in ('/__local/session', '/__local/status', '/__local/command')
                or self.headers.get('Access-Control-Request-Method') != 'POST'
                or not headers <= {'content-type', 'x-local-token'}):
            self.reply(403, {'error': 'Akses ditolak'})
            return
        self.send_response(204)
        self.common_headers()
        self.send_header('Access-Control-Allow-Methods', 'POST')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-Local-Token')
        if self.headers.get('Access-Control-Request-Private-Network') == 'true':
            self.send_header('Access-Control-Allow-Private-Network', 'true')
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_GET(self):
        self.reply(405, {'error': 'Gunakan dashboard resmi.'})

    def do_POST(self):
        if not self.valid_origin():
            self.reply(403, {'error': 'Akses ditolak'})
            return
        supplied = self.headers.get('X-Local-Token', '')
        if (not supplied.isascii() or not secrets.compare_digest(supplied, self.server.token)
                or time.monotonic() >= self.server.expires):
            self.reply(403, {'error': 'Kode sesi salah atau kedaluwarsa.'})
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 256 or self.headers.get_content_type() != 'application/json':
                raise ValueError
            body = json.loads(self.rfile.read(length))
        except (ValueError, TypeError, UnicodeError):
            self.reply(400, {'error': 'Permintaan tidak valid'})
            return
        if self.path == '/__local/session' and body == {}:
            self.reply(200, {'service': 'aquaflow-local', 'contract': CONTRACT, 'ip': self.server.device_ip, 'enabled': self.server.enabled})
            return
        if self.path == '/__local/status' and body == {}:
            try:
                self.reply(200, {'ok': True, 'device': status(self.server.device_ip)})
            except (OSError, ValueError, http.client.HTTPException):
                self.reply(502, {'error': 'Status perangkat tidak dapat dibaca.'})
            return
        if self.path != '/__local/command' or not self.server.enabled:
            self.reply(403, {'error': 'Kontrol belum diaktifkan.'})
            return
        try:
            command = command_string(body)
        except ValueError as e:
            self.reply(400, {'error': str(e)})
            return
        if not self.server.command_lock.acquire(blocking=False):
            self.reply(409, {'error': 'Perintah lain sedang diproses. Gunakan STOP fisik jika mendesak.'})
            return
        try:
            if command != 'stop':
                guard(command, status(self.server.device_ip))
            if time.monotonic() >= self.server.expires:
                self.reply(403, {'error': 'Sesi kedaluwarsa.'})
                return
            text = device_get(self.server.device_ip, '/api/cmd?' + urlencode({'c': command})).decode('utf-8', errors='replace').strip()[:160]
            if not text or any(s in text.lower() for s in ('tidak dikenal', 'ditolak', 'invalid', 'unknown')):
                raise ValueError('Perintah tidak dikonfirmasi oleh firmware.')
            if command == 'start' and text != 'mode AUTO':
                raise ValueError('Firmware tidak mengonfirmasi mode AUTO.')
            if command == 'reset' and text != 'mode IDLE':
                raise ValueError('Firmware tidak mengonfirmasi mode IDLE.')
            if command == 'stop' and text != 'STOP: pompa mati, pintu menutup ke 0%':
                raise ValueError('Respons STOP tidak sesuai firmware v3.3. Periksa alat langsung.')
            if command.startswith('pump=') and text != 'pompa AUTO ' + command.split('=')[1] + ' %':
                raise ValueError('Setelan pompa tidak dikonfirmasi.')
            if command.startswith('gate=') and text != 'pintu ' + command.split('=')[1] + ' %':
                raise ValueError('Target pintu tidak dikonfirmasi.')
            self.reply(200, {'ok': True, 'message': text})
        except ValueError as e:
            self.reply(409, {'error': str(e)})
        except (OSError, http.client.HTTPException):
            self.reply(502, {'error': 'Tidak ada konfirmasi. Periksa alat langsung; jangan ulangi otomatis.'})
        finally:
            self.server.command_lock.release()


def make_server(ip, port=PORT, enabled=False):
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.device_ip = private_ip(ip)
    server.expected_host = f'127.0.0.1:{server.server_port}'
    server.token = secrets.token_urlsafe(32)
    server.expires = time.monotonic() + 3600
    server.enabled = enabled
    server.command_lock = Lock()
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--esp32', required=True, type=private_ip)
    parser.add_argument('--enable-control', action='store_true')
    args = parser.parse_args()
    if args.enable_control:
        print('Aktifkan hanya setelah tim Hardware mengonfirmasi firmware, aktuator, kalibrasi dan pengaman fisik.')
        print('Khusus firmware v1.1.0 PCB v3.3 (level cm, JGA25/TB6612FNG, luap >8,5 cm).')
        print('Pastikan versi firmware terpasang benar; /api/status tidak menyediakan identitas versi.')
        print('STOP mematikan pompa dan menggerakkan pintu menutup. Pastikan lintasan pintu aman.')
        print('Verifikasi pemutus daya fisik, pengaman sensor dan batas gerak motor bersama tim Hardware.')
        if input('Ketik SIAP jika verifikasi fisik sudah dilakukan: ').strip() != 'SIAP':
            parser.exit(1, 'Kontrol tidak diaktifkan.\n')
    with make_server(args.esp32, enabled=args.enable_control) as server:
        print('AquaFlow gateway v2.6 / kontrak v3.3-cm')
        print('Dashboard:', ORIGIN)
        print('Mode:', 'kontrol aktif' if server.enabled else 'hanya baca')
        print('Kode sesi (berlaku 60 menit, jangan dibagikan):', server.token, flush=True)
        print('Ctrl+C menutup gateway, BUKAN mematikan pompa. Gunakan STOP fisik.', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
