import unittest
from unittest.mock import patch
from app_routes import display, china, path, region, media_stats


class AppRoutes(unittest.TestCase):
    def test_rtp(self):
        lines = ["12:00:00 udp 10.0.0.1 12345 r_rtp: 52 s_rtp: 0",
                 "12:00:01 udp 10.0.0.1 12345 r_rtp: 0 s_rtp: 0"]
        self.assertEqual(media_stats(lines, "10.0.0.1", "12345"), [("12:00:00", 52, 0)])
        self.assertFalse(media_stats(lines, "10.0.0.1", "1234"))
        self.assertFalse(media_stats(lines, "0.0.1", "12345"))

    def test_private_output(self):
        with patch("builtins.print") as output:
            display(False, ("CN",), ("192.0.2.1", 12345))
            output.assert_called_once_with("CN")
            display(True, ("CN",), ("192.0.2.1", 12345))
            output.assert_called_with("CN", "192.0.2.1", 12345)

    def test_geoip(self):
        data = b"\x0a\x0e\x0a\x02CN\x12\x08\x0a\x04\x01\x00\x01\x00\x10\x18"
        ranges = china(data)
        self.assertEqual(region("1.0.1.255", ranges), "CN")
        self.assertEqual(region("1.0.2.0", ranges), "outside-CN")

    def test_exit_requires_same_port(self):
        args = (["tun"], ["wifi"], {"host:443"})
        self.assertEqual(path("tun", "host:80", *args), "TUN/unconfirmed")
        self.assertEqual(path("tun", "host:443", *args), "TUN/direct-match")
        self.assertEqual(path("wifi", "host:443", *args), "physical")
        self.assertEqual(path("vpn", "host:443", *args), "other/unconfirmed")
