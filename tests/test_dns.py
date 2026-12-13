import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("dns", Path(__file__).resolve().parents[1]/"src/kiree_doh.py")
dns = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dns)


def fixture():
    return {
        "dns": {"tag": "dns-proxy-in", "servers": [
            {"address": dns.PLAIN[0], "tag": "dns-direct-in", "expectedIPs": ["cn"]},
            {"address": dns.PLAIN[1], "unexpectedIPs": ["cn"]}, dns.PLAIN[2]]},
        "routing": {"rules": [
            {"inboundTag": ["dns-direct-in"], "outboundTag": "direct-out"},
            {"inboundTag": ["dns-proxy-in"], "balancerTag": "proxy-balancer"},
            {"ip": ["cn"], "outboundTag": "direct-out"}]},
        "outbounds": [{"tag": "example"}],
    }


class Tests(unittest.TestCase):
    def test_roundtrip(self):
        c = fixture()
        self.assertTrue(dns.patch(c))
        self.assertFalse(dns.patch(c))
        self.assertEqual(c["routing"], fixture()["routing"])
        self.assertEqual(c["outbounds"], fixture()["outbounds"])
        self.assertTrue(dns.patch(c, True))
        self.assertEqual(c, fixture())

    def test_custom_dns(self):
        c = fixture()
        c["dns"]["servers"][2] = "custom"
        before = copy.deepcopy(c)
        with self.assertRaises(ValueError):
            dns.patch(c)
        self.assertEqual(c, before)

    def test_unknown_route(self):
        c = fixture()
        c["routing"]["rules"].pop(0)
        with self.assertRaises(ValueError):
            dns.patch(c)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        overrides = patch.multiple(dns, ROOT=root, HOME=root, PROFILE=root/"profile",
                                   ACTIVE=root/"active", MARK=root/"managed")
        overrides.start()
        self.addCleanup(overrides.stop)
        self.data = {"networkConfig": {"serviceData": fixture()}, "keep": "unchanged"}
        dns.PROFILE.write_text(json.dumps(self.data))
        dns.ACTIVE.write_text(json.dumps(fixture()))

    def test_restore(self):
        dns.modify()
        self.assertTrue(dns.MARK.exists())
        dns.modify(True)
        self.assertEqual(dns.read(dns.PROFILE), self.data)

    def test_reload_rollback(self):
        with patch.object(dns, "agent", side_effect=["connected", None, RuntimeError(), "disconnected", None]) as agent:
            with self.assertRaises(RuntimeError):
                dns.reload_if_needed(123)
            self.assertEqual(agent.call_count, 5)
        self.assertEqual(dns.read(dns.PROFILE), self.data)

    def test_no_reconnect_if_disconnected(self):
        with patch.object(dns, "agent", return_value="disconnected") as agent:
            dns.reload_if_needed(123)
            agent.assert_called_once_with("status", 123)


if __name__ == "__main__":
    unittest.main()
