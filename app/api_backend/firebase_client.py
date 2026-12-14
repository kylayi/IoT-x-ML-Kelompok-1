"""Admin SDK for server only; import lazily so no credential is needed for health."""
import os
from . import config


def connect():
    import firebase_admin
    from firebase_admin import credentials
    try:
        return firebase_admin.get_app()
    except ValueError:
        path = os.environ.get('GOOGLE_APPLICATION_CREDENTIALS')
        if not path:
            raise RuntimeError('Service Account belum dikonfigurasi')
        return firebase_admin.initialize_app(credentials.Certificate(path), {'databaseURL': config.DATABASE_URL})


def read(path='', limit=None):
    from firebase_admin import db
    ref = db.reference(f'devices/{config.DEVICE_ID}/{path}'.rstrip('/'), app=connect())
    if limit is not None:
        return ref.order_by_child('timestamp').limit_to_last(limit).get()
    return ref.get()


def verify_operator(token):
    from firebase_admin import auth
    if not config.OPERATOR_UID:
        return False
    decoded = auth.verify_id_token(token, app=connect(), check_revoked=True)
    return decoded.get('uid') == config.OPERATOR_UID
