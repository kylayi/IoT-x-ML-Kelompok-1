"""Read-only check from backend identity; never print credentials."""
from app.api_backend import firebase_client


def main():
    try:
        data = firebase_client.read('latest')
        print('[OK] Firebase dapat dibaca. ' + ('Latest tersedia.' if data else 'Latest masih kosong.'))
    except Exception as exc:
        print(f'[GAGAL] {type(exc).__name__}: periksa kredensial, URL dan koneksi internet.')
        raise SystemExit(1)


if __name__ == '__main__':
    main()
