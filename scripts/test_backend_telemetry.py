
import time
import unittest

from unittest.mock import patch

from app.api_backend.main import create_app


class TestBackendTelemetry(unittest.TestCase):

    def setUp(self):
        self.client = create_app().test_client()

        self.headers = {
            "Authorization": "Bearer MOCK_TOKEN"
        }

        # Data khusus pengujian, tidak dikirim ke Firebase.
        self.sample = {
            "timestamp": int(time.time() * 1000),
            "sessionId": "unit-test",
            "inletLpm": 3.1,
            "outletLpm": 3.0,
            "upstreamCm": 4.2,
            "downstreamCm": 3.8,
            "pumpOn": True,
            "sensorValid": True,
            "floatImplemented": False,
            "hardwareCondition": "NORMAL",
        }

    def request_latest(self, reading):

        with patch(
            "app.api_backend.firebase_client.verify_operator",
            return_value=True,
        ), patch(
            "app.api_backend.firebase_client.read",
            return_value=reading,
        ):

            return self.client.get(
                "/api/sensors/latest",
                headers=self.headers,
            )

    def test_valid_reading(self):
        response = self.request_latest(self.sample)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "valid")

    def test_invalid_reading(self):
        self.sample["sensorValid"] = False

        response = self.request_latest(self.sample)

        self.assertEqual(response.json["status"], "invalid")

    def test_stale_reading(self):
        self.sample["timestamp"] -= 120000

        response = self.request_latest(self.sample)

        self.assertEqual(response.json["status"], "stale")

    def test_missing_reading(self):
        response = self.request_latest(None)

        self.assertEqual(response.json["status"], "missing")

    def test_firebase_unavailable(self):

        with patch(
            "app.api_backend.firebase_client.verify_operator",
            return_value=True,
        ), patch(
            "app.api_backend.firebase_client.read",
            side_effect=RuntimeError("Mock connection error"),
        ):

            response = self.client.get(
                "/api/sensors/latest",
                headers=self.headers,
            )

        self.assertEqual(response.status_code, 503)


if __name__ == "__main__":
    unittest.main()
