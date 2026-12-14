
"""Pengujian API AquaFlow dengan autentikasi Firebase asli."""

from getpass import getpass

import requests

from app.api_backend import config


BASE_URL = "http://127.0.0.1:8000"

TIMEOUT = 20


def login_firebase(email, password):
    """Login dan memperoleh Firebase ID Token."""

    url = (
        "https://identitytoolkit.googleapis.com/v1/"
        "accounts:signInWithPassword"
    )

    response = requests.post(
        url,
        params={"key": config.FIREBASE_API_KEY},
        json={
            "email": email,
            "password": password,
            "returnSecureToken": True,
        },
        timeout=TIMEOUT,
    )

    if response.status_code != 200:
        raise RuntimeError(
            f"Login Firebase gagal: HTTP {response.status_code}"
        )

    return response.json()["idToken"]


def test_endpoint(method, endpoint, expected, token=None):
    """Menguji HTTP status setiap endpoint."""

    headers = {}

    if token:
        headers["Authorization"] = f"Bearer {token}"

    response = requests.request(
        method,
        BASE_URL + endpoint,
        headers=headers,
        timeout=TIMEOUT,
    )

    passed = response.status_code == expected
    result = "PASS" if passed else "FAIL"

    print(
        f"[{result}] {method} {endpoint} "
        f"-> HTTP {response.status_code}"
    )

    if not passed:
        print(f"       Expected: HTTP {expected}")

    return passed


def main():
    if not config.FIREBASE_API_KEY:
        raise RuntimeError(
            "FIREBASE_API_KEY belum diisi"
        )

    print("=== AQUAFLOW BACKEND TEST ===")

    email = input("Email Operator: ").strip()
    password = getpass("Password Operator: ")

    print("\nMenghubungkan ke Firebase...")

    token = login_firebase(email, password)

    print("[OK] Login Operator berhasil\n")

    tests = [
        ("GET", "/health", 200, None),
        ("GET", "/api/sensors/latest", 401, None),
        ("GET", "/api/sensors/latest", 401, "invalid-token"),

        ("GET", "/api/status", 200, token),
        ("GET", "/api/sensors/latest", 200, token),
        ("GET", "/api/sensors/history?limit=10", 200, token),

        ("GET", "/api/sensors/history?limit=0", 400, token),
        ("GET", "/api/sensors/history?limit=1001", 400, token),

        ("GET", "/api/predictions/latest", 200, token),
        ("POST", "/api/predict", 503, token),
        ("POST", "/api/control", 403, token),
    ]

    results = []

    for method, endpoint, expected, auth_token in tests:
        results.append(
            test_endpoint(
                method,
                endpoint,
                expected,
                auth_token,
            )
        )

    # Akun Hardware tidak boleh mengakses API Operator.
    if config.HARDWARE_EMAIL and config.HARDWARE_PASSWORD:

        hardware_token = login_firebase(
            config.HARDWARE_EMAIL,
            config.HARDWARE_PASSWORD,
        )

        results.append(
            test_endpoint(
                "GET",
                "/api/sensors/latest",
                403,
                hardware_token,
            )
        )

    print("\n=== TEST SUMMARY ===")
    print(f"Total  : {len(results)}")
    print(f"Passed : {sum(results)}")
    print(f"Failed : {len(results) - sum(results)}")

    if not all(results):
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (requests.RequestException, RuntimeError) as exc:
        print(f"[ERROR] {type(exc).__name__}")
        print("Periksa server, internet, dan konfigurasi Firebase.")
        raise SystemExit(1)
