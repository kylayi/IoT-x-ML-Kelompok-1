
"""Uji baca-tulis Firebase tanpa mengubah data sensor."""

import time
import uuid
from firebase_admin import db
from app.api_backend.firebase_client import connect


def main():
    app = connect()

    test_id = uuid.uuid4().hex

    ref = db.reference(
        f"_diagnostics/{test_id}",
        app=app
    )

    payload = {
        "message": "AquaFlow connection test",
        "timestamp": int(time.time() * 1000),
        "source": "diagnostic-test"
    }

    try:
        ref.set(payload)
        print("[OK] Data berhasil ditulis")

        result = ref.get()

        if result != payload:
            raise RuntimeError("Data hasil baca berbeda")

        print("[OK] Data berhasil dibaca kembali")

    finally:
        ref.delete()
        print("[OK] Data pengujian dibersihkan")


if __name__ == "__main__":
    main()
