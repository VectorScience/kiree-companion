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

    def test_smart_routing_roundtrip(self):
        c = self.data["networkConfig"]["serviceData"]
        c["inbounds"] = [{"tag": "tun-in", "protocol": "tun", "sniffing": {
            "enabled": True, "routeOnly": True, "destOverride": ["http", "tls", "fakedns"]}}]
        rules = c["routing"]["rules"]
        rules[-1:] = [
            {"inboundTag": ["tun-in"], "outboundTag": "direct-out",
             "ip": ["ext:geoip-only-cn-private.dat:" + key for key in ("cn", "private")]},
            {"inboundTag": ["tun-in"], "balancerTag": "proxy-balancer"}]
        dns.PROFILE.write_text(json.dumps(self.data))
        dns.modify()
        active = dns.read(dns.PROFILE)["networkConfig"]["serviceData"]
        self.assertFalse(active["inbounds"][0]["sniffing"]["routeOnly"])
        self.assertEqual(active["routing"]["domainStrategy"], "IPOnDemand")
        self.assertEqual(active["routing"]["rules"], rules)
        self.assertFalse(dns.prepare(active))
        dns.modify(True)
        self.assertEqual(dns.read(dns.PROFILE), self.data)
        c["routing"]["domainStrategy"] = "AsIs"
        dns.prepare(c)
        self.assertTrue(c["inbounds"][0]["sniffing"]["routeOnly"])

    def test_separate_outages(self):
        guard = dns.Recovery()
        for start in [0, 643, 1011, 1340]:
            for i in range(4):
                results = dict.fromkeys(dns.TARGETS, "200")
                results.update(chatgpt="curl28", youtube="curl28")
                self.assertEqual(guard.failed(results, start + i*10), i == 3)
            guard.record_attempt(start + 30)
            for delta in [50, 70]:
                guard.failed(dict.fromkeys(dns.TARGETS, "200"), start + delta)

    def test_restore(self):
        dns.modify()
        self.assertTrue(dns.MARK.exists())
        dns.modify(True)
        self.assertEqual(dns.read(dns.PROFILE), self.data)

    def test_reload_rollback(self):
        with patch.object(dns, "agent", side_effect=["connected", "connected", None, RuntimeError(), "disconnected", None, "connected"]) as agent:
            with self.assertRaises(RuntimeError):
                dns.reload_if_needed(123)
            self.assertEqual(agent.call_count, 7)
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
        self.assertFalse(guard.failed({"c": "403"}, 3))
        for i in (4, 5, 6):
            self.assertFalse(guard.failed(bad, i))
        self.assertTrue(guard.failed(bad, 7))
        guard.record_attempt(7)
        for i in (8, 9, 10, 306):
            self.assertFalse(guard.failed(bad, i))
        self.assertTrue(guard.failed(bad, 307))

    def test_recovery_budget(self):
        guard = dns.Recovery()
        attempts = []
        results = {"x": "curl28", "y": "curl6"}
        for i in range(0, 1800, 20):
            if guard.failed(results, i):
                guard.record_attempt(i)
                attempts.append(i)
        self.assertEqual(attempts, [60, 360, 660])
        self.assertTrue(guard.failed(results, 1860))

    def test_failed_write_removes_only_new_markers(self):
        with patch.object(dns.os, "replace", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                dns.modify()
        self.assertFalse(dns.MARK.exists())
        self.assertEqual(dns.read(dns.PROFILE), self.data)

    def test_mismatch_reloads_restored_profile(self):
        events = []
        def agent(action, pid):
            events.append(action)
            if action == "connect":
                data = dns.read(dns.PROFILE)["networkConfig"]["serviceData"]
                if events.count("connect") == 1:
                    data["routing"]["rules"] = []
                dns.ACTIVE.write_text(json.dumps(data))
            return "connected"
        with patch.object(dns, "agent", side_effect=agent):
            with self.assertRaisesRegex(RuntimeError, "Reload verification"):
                dns.reload_if_needed(123)
        self.assertEqual(events.count("connect"), 2)
        self.assertEqual(dns.read(dns.ACTIVE), fixture())
        self.assertFalse(dns.MARK.exists())
        self.assertEqual(dns.read(dns.PROFILE), self.data)

    def test_cancelled_attempt_is_free(self):
        guard = dns.Recovery()
        for i in range(4):
            ready = guard.failed({"x": "curl28", "y": "curl6"}, i)
        self.assertTrue(ready)
        with patch.object(dns, "agent", side_effect=["connected", "disconnected"]):
            dns.reload_if_needed(123, force=True, on_attempt=lambda: guard.record_attempt(4))
        self.assertEqual(guard.attempts, [])
        self.assertTrue(guard.failed({"x": "curl28", "y": "curl6"}, 5))

    def test_persistent_mismatch_stops_tunnel(self):
        events = []
        def agent(action, pid):
            events.append(action)
            if action == "connect":
                dns.ACTIVE.write_text("{}")
            return "connected"
        with patch.object(dns, "agent", side_effect=agent):
            with self.assertRaisesRegex(RuntimeError, "Rollback verification"):
                dns.reload_if_needed(123)
        self.assertEqual(events[-1], "disconnect")
        self.assertEqual(events.count("connect"), 2)

    def test_undo_releases_all_markers(self):
        self.data["networkConfig"]["serviceData"] = self.multi()
        dns.PROFILE.write_text(json.dumps(self.data))
        dns.modify()
        dns.modify(True)
        self.assertFalse(list(dns.HOME.glob("*managed")))
        custom = self.multi()
        dns.prepare(custom)
        self.data["networkConfig"]["serviceData"] = custom
        dns.PROFILE.write_text(json.dumps(self.data))
        dns.modify(True)
        self.assertEqual(dns.read(dns.PROFILE), self.data)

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


class ProbeTests(unittest.TestCase):
    def test_one_success_does_not_mask_outage(self):
        r = {"google": "curl28/1/2/0/6000", "youtube": "curl6/0/0/0/1",
             "chatgpt": "curl35/2/3/0/8", "cloudflare": "200/1/2/3/4"}
        guard = dns.Recovery()
        self.assertEqual([guard.failed(r, i) for i in range(4)], [False] * 3 + [True])

    def test_one_persistent_site_with_three_retries(self):
        guard = dns.Recovery()
        r = dict(g="204", y="curl28/5/6/0/6000/142.251.151.4", c="200", a="403")
        self.assertEqual([guard.failed(r, i) for i in range(4)], [False] * 4)

    def test_failed_candidate_reverts(self):
        with patch.object(dns.subprocess, "run") as run, patch.object(dns, "probe", return_value="curl28"), patch.object(dns, "log"), patch.object(dns.Path, "read_text", return_value="kiree.exe"):
            run.return_value.stdout = b"Selects: proxy-out-1"
            dns.choose_site("ace", ["proxy-out-1", "proxy-out-2"], 0)
            self.assertEqual(run.call_args_list[0].args[0][-2:], ["--server=127.0.0.1:49376", "site-ace"])
            self.assertEqual(run.call_args_list[1].args[0][-1], "proxy-out-2")
            self.assertEqual(run.call_args_list[2].args[0][-1], "-r")

    def test_site_switch_then_release(self):
        state = {}
        cfg = dict(api=dns.CONTROL, outbounds=[dict(tag="proxy-out-1"), dict(tag="proxy-out-2")])
        with patch.object(dns, "choose_site") as choose:
            for t in (0, 5, 20):
                dns.switch_sites(state, {"youtube": 3}, t, cfg)
            self.assertEqual(choose.call_count, 2)
            dns.switch_sites(state, {}, 150, cfg)
            self.assertIsNone(choose.call_args.args[-1])
            self.assertFalse(state)

    def test_second_site_must_also_persist(self):
        guard = dns.Recovery()
        for t in range(12):
            self.assertFalse(guard.failed({"x":"curl28", "y":"200"}, t))
        for t in range(4):
            self.assertEqual(guard.failed({"x":"curl28", "y":"curl28"}, t+12), t == 3)

    def test_alternating_targets_never_accumulate(self):
        guard = dns.Recovery()
        for i in range(10):
            r = {"a": "200", "b": "200"}
            r["ab"[i % 2]] = "curl28"
            self.assertFalse(guard.failed(r, i))

    def test_retry_success_clears_only_that_site(self):
        guard = dns.Recovery()
        guard.failed({"a": "curl6", "b": "curl28"}, 0)
        guard.failed({"a": "401", "b": "curl28"}, 1)
        self.assertEqual(guard.streaks, {"b": 2})

    def test_alternate_uses_same_hostname(self):
        with patch.object(dns.http.client, "HTTPSConnection") as connection, patch.object(
                dns, "probe", return_value="204") as probe:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"Answer":[{"type":1,"data":"127.0.0.1"},{"type":1,"data":"8.8.8.8"}]}'
            self.assertIn("pinned=204", dns.compare_address("google", "curl28/1/2/0/6000/1.2.3.4"))
            probe.assert_called_once_with(dns.TARGETS["google"], "8.8.8.8")

    def test_bad_probe_tool_is_not_an_outage(self):
        guard = dns.Recovery()
        for i in range(6):
            self.assertFalse(guard.failed(dict.fromkeys("abcd", "invalid"), i))

    def test_controls_are_not_votes(self):
        self.assertFalse(set(dns.CONTROLS) & set(dns.TARGETS))
        self.assertEqual(len(dns.TARGETS), 5)


if __name__ == "__main__":
    unittest.main()
