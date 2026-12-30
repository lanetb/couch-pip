import asyncio
import sys
import unittest
from unittest.mock import patch
import mirror


class Startup(unittest.IsolatedAsyncioTestCase):
    async def test_fast_failure(self):
        r = mirror.Receiver()
        def fake(port, code, audio, ident):
            return [sys.executable, "-c", f"print('Error: permission denied {code}');exit(125)"]
        with patch.object(mirror, 'command', fake):
            result = await r.start(True)
        self.assertFalse(result['running'])
        self.assertIn("permission denied", result['error'])
        self.assertIn("125", result['error'])
        self.assertNotIn(r.code, result['error'])
        self.assertFalse(r.servers)

    async def test_late_failure(self):
        r = mirror.Receiver()
        with patch.object(mirror, 'command', return_value=[sys.executable,'-c',
                "import time;time.sleep(1.5);print('dnssd_register failed');exit(1)"]):
            self.assertTrue((await r.start(False))['running'])
            await asyncio.wait_for(asyncio.gather(*list(r.tasks)), 4)
        self.assertIn("AirPlay discovery",r.status()['error'])
        self.assertFalse(r.servers)

    def test_image(self):
        self.assertIn("Receiver image missing", mirror.failure(b"Error: localhost/couch-air:1: image not known",125,True,"123456"))


if __name__ == '__main__':
    unittest.main()
