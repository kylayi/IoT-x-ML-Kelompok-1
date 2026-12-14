"""Flask WSGI API. Monitoring is independent of this API via Firebase Web SDK."""
from functools import wraps
from flask import Flask, jsonify, request
from . import config, firebase_client, inference, control
from .data_validator import telemetry_status


def create_app():
    app = Flask(__name__)

    @app.after_request
    def cors(response):
        origin = request.headers.get('Origin')
        if config.FRONTEND_ORIGIN and origin == config.FRONTEND_ORIGIN:
            response.headers['Access-Control-Allow-Origin'] = origin
            response.headers['Vary'] = 'Origin'
            response.headers['Access-Control-Allow-Headers'] = 'Authorization, Content-Type'
            response.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
        response.headers['Cache-Control'] = 'no-store'
        return response

    def operator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            header = request.headers.get('Authorization', '')
            if not header.startswith('Bearer '):
                return jsonify(error='Autentikasi diperlukan'), 401
            try:
                allowed = firebase_client.verify_operator(header[7:])
            except Exception:
                return jsonify(error='Token tidak valid atau autentikasi tidak tersedia'), 401
            if not allowed:
                return jsonify(error='Akses operator ditolak'), 403
            try:
                return view(*args, **kwargs)
            except Exception:
                app.logger.error('Permintaan Firebase gagal; periksa konfigurasi server')
                return jsonify(error='Firebase belum dapat diakses'), 503
        return wrapped

    @app.get('/health')
    def health():
        return jsonify(ok=True, stage=1, ml_enabled=False, control_enabled=False)

    @app.get('/api/status')
    @operator
    def status():
        latest = firebase_client.read('latest')
        return jsonify(sensor_status=telemetry_status(latest, stale_ms=config.STALE_MS),
                       health=firebase_client.read('health'), ml=inference.status(), control=control.status())

    @app.get('/api/sensors/latest')
    @operator
    def latest():
        data = firebase_client.read('latest')
        return jsonify(data=data, status=telemetry_status(data, stale_ms=config.STALE_MS))

    @app.get('/api/sensors/history')
    @operator
    def history():
        limit = request.args.get('limit', 100, type=int)
        if not 1 <= limit <= 1000:
            return jsonify(error='limit 1–1000'), 400
        rows = firebase_client.read('history', limit) or {}
        return jsonify(records=sorted(rows.values(), key=lambda x:x.get('timestamp',0)))

    @app.get('/api/predictions/latest')
    @operator
    def prediction():
        return jsonify(data=None, **inference.status())

    @app.post('/api/predict')
    @operator
    def predict():
        return jsonify(**inference.status()), 503

    @app.post('/api/control')
    @operator
    def command():
        return jsonify(**control.status()), 403

    return app


app = create_app()
if __name__ == '__main__':
    app.run(host='127.0.0.1', port=8000, debug=False)
