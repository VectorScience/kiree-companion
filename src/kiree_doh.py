"""Per-user Kiree DoH adapter. Never persist the account or node configuration."""
import ctypes
import datetime
import http.client
import json
import os
from pathlib import Path
import sys
import tempfile
import time

HOME = Path(__file__).resolve().parent
ROOT = Path(os.environ["APPDATA"]) / "com.fyrolabs/kiree"
PROFILE = ROOT / "provider_config.json"
ACTIVE = ROOT / "xray/config.json"
MARK = HOME / "dns-managed"
PLAIN = ("114.114.114.114", "1.1.1.1", "8.8.8.8")
DOH = tuple("https://" + ip + "/dns-query" for ip in ("1.12.12.12", *PLAIN[1:]))


def read(path):
    return json.loads(path.read_bytes())


def log(message):
    path = HOME / "DoH.log"
    if path.exists() and path.stat().st_size > 262144:
        path.replace(HOME / "DoH.previous.log")
    with path.open("a", encoding="utf8") as f:
        print(datetime.datetime.now().isoformat(timespec="seconds"), message, file=f)


def patch(config, undo=False):
    """Only change three addresses in the tested Smart China layout."""
    dns = config["dns"]
    direct, proxy, fallback = servers = dns["servers"]
    rules = config["routing"]["rules"]
    if not (dns.get("tag") == "dns-proxy-in"
            and direct.get("tag") == "dns-direct-in"
            and direct.get("expectedIPs") and proxy.get("unexpectedIPs")
            and any("dns-direct-in" in r.get("inboundTag", []) and r.get("outboundTag") == "direct-out" for r in rules)
            and any("dns-proxy-in" in r.get("inboundTag", []) and r.get("balancerTag") == "proxy-balancer" for r in rules)):
        raise ValueError("Unsupported DNS routing")
    current = direct["address"], proxy["address"], fallback
    target = PLAIN if undo else DOH
    if current == target:
        return False
    if current not in (PLAIN, DOH):
        raise ValueError("Custom DNS detected")
    direct["address"], proxy["address"], servers[2] = target
    return True


def modify(undo=False):
    if undo and not MARK.exists():
        return
    original = PROFILE.read_bytes()
    data = json.loads(original)
    if not patch(data["networkConfig"]["serviceData"], undo):
        return
    with tempfile.NamedTemporaryFile(dir=ROOT, delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf8")
        if PROFILE.read_bytes() != original:
            raise RuntimeError("Profile updated concurrently")
        if not undo:
            MARK.touch()
        os.replace(tmp, PROFILE)
        log("restored" if undo else "DoH applied")
    finally:
        tmp.unlink(missing_ok=True)


def agent(action, pid):
    app = Path((HOME / "kiree.path").read_text(encoding="utf-8-sig").strip())
    port = int(read(app.with_name("agent.run"))["port"])
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    try:
        body = {"appDataPath": str(ROOT), "pid": pid} if action == "connect" else {}
        conn.request("GET" if action == "status" else "POST", "/vpn/" + action,
                     json.dumps(body), {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError("Agent HTTP error")
        if action == "status":
            return json.loads(response.read())["status"]
    finally:
        conn.close()


def reload_if_needed(pid):
    before = read(ACTIVE)
    if not patch(before) or agent("status", pid) != "connected":
        return
    modify()
    service = read(PROFILE)["networkConfig"]["serviceData"]
    if any(service[k] != before[k] for k in ("routing", "dns")):
        raise ValueError("Profile changed")
    agent("disconnect", pid)
    try:
        agent("connect", pid)
        after = read(ACTIVE)
        if agent("status", pid) != "connected" or any(
                after[k] != before[k] for k in ("routing", "dns")):
            raise RuntimeError("Reload verification failed")
        log("reconnected with original routing")
    except Exception:
        modify(True)
        if agent("status", pid) == "disconnected":
            agent("connect", pid)
        raise


def watch(pid):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = kernel.OpenProcess.restype = ctypes.c_void_p
    lock = kernel.CreateMutexW(None, False, "Local\\KireeCompanion.DNS")
    if not lock or ctypes.get_last_error() == 183:
        return
    handle = kernel.OpenProcess(0x100000, False, pid)
    if not handle:
        return
    def running(ms):
        return kernel.WaitForSingleObject(ctypes.c_void_p(handle), ms) == 258
    seen = loaded = None
    last_attempt = -100
    log("watching")
    while running(500):
        try:
            if PROFILE.exists() and PROFILE.stat().st_mtime_ns != seen:
                modify()
                seen = PROFILE.stat().st_mtime_ns
            if not ACTIVE.exists() or ACTIVE.stat().st_mtime_ns == loaded:
                continue
            stamp = ACTIVE.stat().st_mtime_ns
            if patch(read(ACTIVE)):
                if not running(2000):
                    break
                if ACTIVE.stat().st_mtime_ns != stamp:
                    continue
                if time.monotonic() - last_attempt < 60:
                    continue
                last_attempt = time.monotonic()
                reload_if_needed(pid)
            loaded = ACTIVE.stat().st_mtime_ns
        except Exception as error:
            # Never print profile content, URLs or response bodies.
            log(type(error).__name__)
            if not running(5000):
                break
    log("stopped")


if __name__ == "__main__":
    if sys.argv[1:] == ["undo"]:
        if PROFILE.exists():
            modify(True)
    elif len(sys.argv) == 3 and sys.argv[1] == "watch":
        watch(int(sys.argv[2]))
    else:
        raise SystemExit("usage: kiree_doh.py watch PID | undo")
