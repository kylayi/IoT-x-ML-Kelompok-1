import unittest
from app.api_backend import inference, control

class TestDisabled(unittest.TestCase):
    def test_ml_disabled(self):
        self.assertFalse(inference.status()['enabled'])
    def test_control_disabled(self):
        self.assertFalse(control.status()['enabled'])
