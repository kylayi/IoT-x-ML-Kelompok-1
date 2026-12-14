import unittest
from unittest.mock import Mock, patch
from scripts import hardware_gateway as g

class TestGateway(unittest.TestCase):
    @patch.object(g, 'persist_local')
    @patch.object(g, 'get_reading', return_value={'timestamp':123, 'hardwareCondition':'NORMAL','sensorValid':True})
    def test_atomic_write(self, read, persist):
        fb = Mock()
        self.assertTrue(g.run_once(fb))
        payload = fb.patch.call_args.args[0]
        key = next(k for k in payload if k.startswith('history/'))
        self.assertEqual(payload['latest'], payload[key])
        self.assertEqual(persist.call_args.args[0]['recordId'], key.split('/')[1])
        self.assertTrue(payload['health/online'])
    @patch.object(g, 'persist_local')
    @patch.object(g, 'get_reading', side_effect=TimeoutError)
    def test_offline(self, read, persist):
        fb = Mock()
        self.assertFalse(g.run_once(fb))
        self.assertFalse(fb.patch.call_args.args[0]['health/online'])
        persist.assert_not_called()
    @patch.object(g, 'persist_local')
    @patch.object(g, 'get_reading', return_value={'timestamp':123,'hardwareCondition':'NORMAL','sensorValid':True})
    def test_firebase_failure_preserves_local(self, read, persist):
        fb = Mock()
        fb.patch.side_effect = RuntimeError('offline')
        self.assertFalse(g.run_once(fb))
        persist.assert_called_once()
