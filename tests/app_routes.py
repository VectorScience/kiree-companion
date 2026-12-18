"""Read-only Windows integration check. No packet contents or account data."""
import argparse
import ipaddress
import json
import os
import re
from datetime import datetime
from pathlib import Path
import subprocess


def fields(data):
    """Decode the varint and length-delimited fields in Xray's GeoIPList."""
    stream = iter(data)

    def number(byte):
        value = byte & 127
        shift = 7
        while byte & 128:
            byte = next(stream)
            value |= (byte & 127) << shift
            shift += 7
        return value

    for first in stream:
        key = number(first)
        wire = key & 7
        if wire == 0:
            value = number(next(stream))
        elif wire == 2:
            value = bytes(next(stream) for _ in range(number(next(stream))))
        else:
            raise ValueError("Unsupported GeoIP encoding")
        yield key >> 3, value


def china(data):
    ranges = set()
    for field, entry in fields(data):
        if field != 1:
            continue
        parts = list(fields(entry))
        if (1, b"CN") not in parts:
            continue
        for tag, cidr in parts:
            if tag == 2:
                item = dict(fields(cidr))
                if len(item[1]) == 4:
                    ranges.add((int.from_bytes(item[1], "big"), item.get(2, 0)))
    if not ranges:
        raise ValueError("Missing CN ranges")
    return ranges


def region(ip, ranges):
    n = int(ipaddress.IPv4Address(ip))
    return "CN" if any((n >> k << k, 32-k) in ranges for k in range(33)) else "outside-CN"


def path(local, remote, tun, physical, exits):
    if local in physical:
        return "physical"
    if local in tun:
        return "TUN/direct-match" if remote in exits else "TUN/unconfirmed"
    return "other/unconfirmed"


def media_stats(lines, ip, port):
    samples = []
    for line in lines:
        if not re.search(r"(?<![0-9.])" + re.escape(ip) + r"(?![0-9.])", line) or not re.search(r"(?<![0-9])" + re.escape(port) + r"(?![0-9])", line):
            continue
        clock = re.search(r"[0-9]{2}:[0-9]{2}:[0-9]{2}", line)
        counts = dict(re.findall(r"([sr]_rtp): ([0-9]+)", line))
        if clock and len(counts) == 2 and any(int(v) for v in counts.values()):
            samples.append((clock.group(), int(counts["r_rtp"]), int(counts["s_rtp"])))
    return samples


def display(verbose, public, details):
    print(*public, *(details if verbose else ()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verbose", action="store_true",
                        help="Include IPs, ports, process IDs, RTC times and counters. Keep private.")
    verbose = parser.parse_args().verbose
    root = Path(os.environ["APPDATA"]) / "com.fyrolabs/kiree/xray"
    ranges = china((root / "geoip-only-cn-private.dat").read_bytes())
    script = r"""
    $ErrorActionPreference='Stop'
    $physical=@((Get-NetAdapter -Physical).ifIndex)
    $ips=Get-NetIPAddress -AddressFamily IPv4
    $apps=@{}
    Get-Process -Name Weixin,WeChat,WeChatAppEx,Feishu,Lark,FeishuMeeting,LarkMeeting,ByteMeeting,video_conference_sdk,kiree-xray -ErrorAction SilentlyContinue |
        ForEach-Object {
            $name=$_.ProcessName
            if ($name -in 'Feishu','Lark') {
                try {
                    if ($_.Modules.ModuleName -contains 'VolcEngineRTC.dll') { $name='Feishu-RTC' }
                } catch { Write-Warning 'RTC module check unavailable' -WarningAction SilentlyContinue }
            }
            $apps[[string]$_.Id]=$name
        }
    @{apps=$apps;physical=@(($ips|Where-Object {$_.InterfaceIndex -in $physical}).IPAddress)
      tun=@(($ips|Where-Object InterfaceAlias -eq kireetun).IPAddress)}|ConvertTo-Json -Compress
    """
    info = json.loads(subprocess.check_output(["powershell.exe", "-NoProfile", "-Command", script]))
    if not info["tun"] or "kiree-xray" not in info["apps"].values():
        raise SystemExit("Kiree TUN not active")
    media = {"Feishu-RTC", "video_conference_sdk", "FeishuMeeting", "LarkMeeting", "ByteMeeting"}
    owners = {pid: app for pid, app in info["apps"].items() if app in media}
    display(verbose, ("RTC/meeting processes:", len(owners)), (owners,))
    udp = subprocess.check_output(["netstat.exe", "-ano", "-p", "UDP"]).decode("ascii", "ignore")
    folder = Path(os.environ["APPDATA"]) / "LarkShell/sdk_storage/log/native-pc-sdk/rtc-sdk"
    logs = sorted(folder.glob(datetime.now().strftime("%Y-%m-%d_*rtclog.log")))
    lines = []
    if owners and logs:
        try:
            with logs[-1].open("rb") as stream:
                stream.seek(max(0, logs[-1].stat().st_size - 512000))
                lines = stream.read().decode(errors="ignore").splitlines()
        except OSError:
            print("RTC statistics unavailable")
    for line in udp.splitlines():
        cols = line.split()
        if len(cols) == 4 and cols[3] in owners:
            ip, port = cols[1].rsplit(":", 1)
            adapter = "TUN" if ip in info["tun"] else "physical" if ip in info["physical"] else "other/wildcard"
            display(verbose, ("UDP binding", owners[cols[3]], adapter), (cols[3], port))
            samples = media_stats(lines, ip, port)
            if samples:
                display(verbose, ("  RTC counters found in local log",), (samples[-2:],))
    rows = []
    for line in subprocess.check_output(["netstat.exe", "-ano", "-p", "TCP"]).decode("ascii", "ignore").splitlines():
        cols = line.split()
        if len(cols) != 5 or cols[3] != "ESTABLISHED" or cols[4] not in info["apps"]:
            continue
        local = cols[1].split(":")[0]
        if not local.startswith("127."):
            rows.append((info["apps"][cols[4]], local, cols[2]))
    exits = {r for app, local, r in rows if app == "kiree-xray" and local in info["physical"]}
    for label, names in [("WeChat", ["Weixin", "WeChat", "WeChatAppEx"]),
                         ("Feishu shared", ["Feishu", "Lark"]),
                         ("Meeting/RTC process", media)]:
        samples = sorted({(app, remote, region(remote.split(":")[0], ranges),
                           path(local, remote, info["tun"], info["physical"], exits))
                          for app, local, remote in rows if app in names})
        print(label, len(samples), "TCP endpoints" if samples else "NOT OBSERVED")
        for row in samples:
            display(verbose, (" ", row[0], *row[2:]), (row[1],))
    print("Meeting audio/video UDP: peer NOT VERIFIED (remote address unavailable)")


if __name__ == "__main__":
    main()
