import unittest
from unittest.mock import patch
try:
    from app.api_backend.main import create_app
except ModuleNotFoundError as exc:
    if exc.name != 'flask': raise
    create_app = None

@unittest.skipIf(create_app is None, 'Flask belum terpasang')
class TestAPI(unittest.TestCase):
    def setUp(self): self.client = create_app().test_client()
    def test_health(self): self.assertEqual(self.client.get('/health').status_code, 200)
    def test_auth_required(self): self.assertEqual(self.client.get('/api/sensors/latest').status_code, 401)
    @patch('app.api_backend.firebase_client.verify_operator',return_value=True)
    def test_control_locked(self, mock): self.assertEqual(self.client.post('/api/control',headers={'Authorization':'Bearer TEST'}).status_code,403)
    @patch('app.api_backend.firebase_client.verify_operator',return_value=True)
    def test_ml_locked(self,mock): self.assertEqual(self.client.post('/api/predict',headers={'Authorization':'Bearer TEST'}).status_code,503)
