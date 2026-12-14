import unittest
from app.api_backend.data_validator import normalize_hardware, telemetry_status

RAW = dict(level_hulu=42, level_hilir=38.5, q_in=3.1, q_out=3.05, pompa_pct=70, pintu_pct=100, mode='AUTO', kondisi='NORMAL')

class TestTelemetry(unittest.TestCase):
    def test_conversion(self):
        data=normalize_hardware(RAW,'uji',1000)
        self.assertEqual(data['upstreamCm'],4.2)
        self.assertEqual(data['downstreamCm'],3.85)
        self.assertTrue(data['pumpOn'])
        self.assertNotIn('floatSafe',data)
        self.assertEqual(telemetry_status(data,now=1000),'valid')
    def test_invalid(self):
        data=normalize_hardware(dict(RAW,level_hulu=None),'uji',1000)
        self.assertFalse(data['sensorValid'])
        self.assertNotIn('upstreamCm',data)
        self.assertEqual(telemetry_status(data,now=1000),'invalid')
    def test_zero_valid(self):
        self.assertTrue(normalize_hardware(dict(RAW,q_in=0,q_out=0,pompa_pct=0),'uji')['sensorValid'])
    def test_stale(self):
        self.assertEqual(telemetry_status(normalize_hardware(RAW,'uji',1000),now=32000),'stale')
    def test_boolean_not_numeric(self):
        self.assertFalse(normalize_hardware(dict(RAW,q_in=True),'uji')['sensorValid'])
    def test_missing_pump(self):
        data=normalize_hardware(dict(RAW,pompa_pct=None),'uji')
        self.assertFalse(data['sensorValid']); self.assertNotIn('pumpOn',data)
