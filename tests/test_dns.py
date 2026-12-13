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
        with patch.object(dns, "agent", side_effect=["connected", "connected", None, RuntimeError(), "disconnected", None]) as agent:
            with self.assertRaises(RuntimeError):
                dns.reload_if_needed(123)
            self.assertEqual(agent.call_count, 6)
        self.assertEqual(dns.read(dns.PROFILE), self.data)

    def test_no_reconnect_if_disconnected(self):
        with patch.object(dns, "agent", return_value="disconnected") as agent:
            dns.reload_if_needed(123)
            agent.assert_called_once_with("status", 123)


    def multi(self):
        c = fixture()
        c["outbounds"] = [{"tag": "proxy-out-1"}, {"tag": "proxy-out-2"},
                          {"tag": "block-out", "protocol": "blackhole"}]
        c["routing"]["balancers"] = [
            {"tag": "proxy-balancer", "selector": ["proxy-out"],
             "strategy": {"type": "random"}, "fallbackTag": "proxy-out-1"}]
        c["observatory"] = {"probeInterval": "30s", "enableConcurrency": False,
                            "subjectSelector": ["proxy-out"],
                            "probeUrl": "https://www.google.com/generate_204"}
        return c

    def test_pool_preserves_rules_and_nodes(self):
        c = self.multi()
        self.assertTrue(dns.pool(c))
        self.assertEqual(c["routing"]["rules"], self.multi()["routing"]["rules"])
        self.assertEqual(c["outbounds"], self.multi()["outbounds"])
        b = c["routing"]["balancers"][0]
        self.assertEqual(b["fallbackTag"], "block-out")
        self.assertEqual(b["strategy"]["type"], "leastPing")
        self.assertTrue(c["observatory"]["enableConcurrency"])
        self.assertFalse(dns.pool(c))
        self.assertTrue(dns.pool(c, True))
        self.assertEqual(c, self.multi())

    def test_existing_doh_not_owned(self):
        c = self.multi()
        dns.patch(c)
        data = {"networkConfig": {"serviceData": c}}
        dns.PROFILE.write_text(json.dumps(data))
        dns.modify()
        self.assertFalse(dns.MARK.exists())
        dns.modify(True)
        self.assertEqual(dns.read(dns.PROFILE), data)

    def test_custom_and_single_untouched(self):
        c = self.multi()
        c["outbounds"].pop(0)
        self.assertFalse(dns.pool(c))
        c = self.multi()
        c["observatory"]["probeInterval"] = "1m"
        self.assertFalse(dns.pool(c))

    def test_recovery_threshold(self):
        guard = dns.Recovery()
        bad = {"a": "curl28", "b": "curl6", "c": "curl35"}
        for i in range(2):
            self.assertFalse(guard.failed(bad, i))
        self.assertFalse(guard.failed(dict(bad, c="403"), 3))
        for i in (4, 5):
            self.assertFalse(guard.failed(bad, i))
        self.assertTrue(guard.failed(bad, 6))
        for i in (7, 8, 9, 305):
            self.assertFalse(guard.failed(bad, i))
        self.assertTrue(guard.failed(bad, 306))

    def test_recovery_budget(self):
        guard = dns.Recovery()
        attempts = [i for i in range(0, 1800, 20) if guard.failed({"x": "curl28"}, i)]
        self.assertEqual(attempts, [40, 340, 640])
        self.assertTrue(guard.failed({"x": "curl28"}, 1840))

    def test_manual_disconnect_wins(self):
        with patch.object(dns, "agent", side_effect=["connected", "disconnected"]) as call:
            dns.reload_if_needed(123, force=True)
            self.assertEqual([c.args[0] for c in call.call_args_list], ["status", "status"])

    def test_reconnect_verifies(self):
        config = self.multi()
        dns.prepare(config)
        dns.ACTIVE.write_text(json.dumps(config))
        dns.PROFILE.write_text(json.dumps({"networkConfig": {"serviceData": config}}))
        with patch.object(dns, "agent", side_effect=["connected", "connected", None, None, "connected"]) as call:
            dns.reload_if_needed(123, force=True)
            self.assertEqual([c.args[0] for c in call.call_args_list],
                             ["status", "status", "disconnect", "connect", "status"])


if __name__ == "__main__":
    unittest.main()
