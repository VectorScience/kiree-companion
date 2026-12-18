"""Per-user Kiree DoH adapter. Never persist the account or node configuration."""
import concurrent.futures
import subprocess
import re
import ctypes
import datetime
import http.client
import ipaddress
from urllib.parse import urlsplit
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


CONTROL = {"listen": "127.0.0.1:49376", "tag": "companion-local", "services": ["RoutingService"]}


def site_pool(config, undo=False):
    routing = config["routing"]
    groups, rules = routing.get("balancers", []), routing["rules"]
    if not groups or not rules or rules[-1] != dict(ruleTag="99-default", inboundTag=["tun-in"],
                                                     balancerTag="proxy-balancer"):
        return False
    if groups[0] != dict(tag="proxy-balancer", selector=["proxy-out"],
                         strategy={"type": "leastPing"}, fallbackTag="block-out"):
        return False
    sites = [dict(groups[0], tag="site-" + name) for name in TARGETS]
    routes = [dict(ruleTag=b["tag"], inboundTag=["tun-in"], balancerTag=b["tag"],
                   domain=["full:" + urlsplit(url).hostname]) for b, url in zip(sites, TARGETS.values())]
    if undo:
        if (config.get("api") != CONTROL or groups[1:] != sites
                or rules[-1-len(routes):-1] != routes):
            return False
        del groups[1:], rules[-1-len(routes):-1], config["api"]
    else:
        if len(groups) != 1 or "api" in config:
            return False
        config["api"] = CONTROL.copy()
        groups.extend(sites)
        rules[-1:-1] = routes
    return True


def choose_site(name, nodes, attempt):
    exe = Path((HOME / "kiree.path").read_text(encoding="utf-8-sig").strip()).with_name("kiree-xray.exe")
    args = [str(exe), "api", "bo", "--server=" + CONTROL["listen"], "-b", "site-" + name]
    def command(argv):
        return subprocess.run(argv, capture_output=True, check=True, timeout=5,
                              creationflags=subprocess.CREATE_NO_WINDOW).stdout.decode("ascii", "ignore")

    if attempt is None:
        command(args + ["-r"])
        return
    info = command([str(exe), "api", "bi", args[3], args[5]])
    current = re.findall(r"proxy-out-[0-9]+", info)
    alternatives = [node for node in nodes if node not in current]
    if not alternatives:
        alternatives = [node for node in nodes if node not in current[:1]]
    if not alternatives:
        return
    choice = alternatives[attempt % len(alternatives)]
    command(args + [choice])
    verified = False
    try:
        verified = reachable(probe(TARGETS[name]))
        log(f"site {name} selection {choice} verified={verified}")
    finally:
        if not verified:
            command(args + ["-r"])


def switch_sites(state, streaks, now, config):
    if config.get("api") != CONTROL:
        return
    nodes = [o["tag"] for o in config["outbounds"] if o["tag"].startswith("proxy-out-")]
    if len(nodes) < 2:
        return
    for name in TARGETS:
        count = streaks.get(name, 0)
        index, last = state.get(name, (0, -999))
        if count >= RETRIES and now - last >= 15:
            choose_site(name, nodes, index)
            state[name] = index + 1, now
        elif not count and name in state and now - last >= 120:
            choose_site(name, nodes, None)
            del state[name]


def pool(config, undo=False):
    if undo and site_pool(config, True):
        pool(config, True)
        return True
    changed = base_pool(config, undo)
    return (not undo and site_pool(config)) or changed


def base_pool(config, undo=False):
    """Only the stock multi-node Kiree pool, never a manually selected server."""
    groups = config["routing"].get("balancers", [])
    nodes = [x for x in config["outbounds"] if x["tag"].startswith("proxy-out")]
    if len(nodes) < 2 or len(groups) != 1:
        return False
    group = groups[0]
    obs = config.get("observatory", {})
    if not (group.get("tag") == "proxy-balancer" and group.get("selector") == ["proxy-out"]
            and obs.get("subjectSelector") == ["proxy-out"]
            and obs.get("probeUrl") == "https://www.google.com/generate_204"
            and any(x["tag"] == "block-out" and x["protocol"] == "blackhole"
                    for x in config["outbounds"])
            and any(x["tag"] == "proxy-out-1" for x in nodes)):
        return False
    stock = ({"type": "random"}, "proxy-out-1", False, "30s")
    healthy = ({"type": "leastPing"}, "block-out", True, "20s")
    observed = (group.get("strategy"), group.get("fallbackTag"),
                obs.get("enableConcurrency"), obs.get("probeInterval"))
    if observed != (healthy if undo else stock):
        return False
    group["strategy"], group["fallbackTag"], obs["enableConcurrency"], obs["probeInterval"] = (
        stock if undo else healthy)
    return True


def tun_sniff(config):
    return next((i.get("sniffing") for i in config.get("inbounds", [])
                 if i.get("tag") == "tun-in" and i.get("protocol") == "tun"), None)


def smart_route(config, undo=False):
    # Re-resolve sniffed hosts before the GeoIP rules, not after the catch-all.
    sniff = tun_sniff(config)
    routing = config["routing"]
    rules = routing["rules"]
    if sniff != {"enabled": True, "routeOnly": not undo,
                 "destOverride": ["http", "tls", "fakedns"]}:
        return False
    if len(rules) < 2:
        return False
    direct, default = rules[-2:]
    if not (direct.get("inboundTag") == default.get("inboundTag") == ["tun-in"]
            and direct.get("outboundTag") == "direct-out"
            and direct.get("ip") == ["ext:geoip-only-cn-private.dat:" + k for k in ("cn", "private")]
            and default.get("balancerTag") == "proxy-balancer"):
        return False
    if undo:
        if routing.get("domainStrategy") != "IPOnDemand":
            return False
        del routing["domainStrategy"]
    elif "domainStrategy" in routing:
        return False
    else:
        routing["domainStrategy"] = "IPOnDemand"
    sniff["routeOnly"] = undo
    return True


def matches(config, expected):
    return tun_sniff(config) == tun_sniff(expected) and all(
        config.get(k) == expected.get(k) for k in ("routing", "dns", "observatory", "api"))


def prepare(config):
    dns_changed = patch(config)
    return any((pool(config), smart_route(config), dns_changed))


def modify(undo=False):
    pool_mark = HOME / "pool-managed"
    route_mark = HOME / "route-managed"
    markers = (MARK, pool_mark, route_mark)
    if undo and not any(m.exists() for m in markers):
        return
    original = PROFILE.read_bytes()
    data = json.loads(original)
    config = data["networkConfig"]["serviceData"]
    dns_changed = (not undo or MARK.exists()) and patch(config, undo)
    pool_changed = (not undo or pool_mark.exists()) and pool(config, undo)
    route_changed = (not undo or route_mark.exists()) and smart_route(config, undo)
    changes = (dns_changed, pool_changed, route_changed)
    if not any(changes):
        if undo:
            for marker in markers:
                marker.unlink(missing_ok=True)
        return
    with tempfile.NamedTemporaryFile(dir=ROOT, delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf8")
        if PROFILE.read_bytes() != original:
            raise RuntimeError("Profile updated concurrently")
        created = []
        try:
            if not undo:
                for marker, changed in zip(markers, changes):
                    if changed and not marker.exists():
                        marker.touch(exist_ok=False)
                        created.append(marker)
            os.replace(tmp, PROFILE)
        except Exception:
            for marker in created:
                marker.unlink(missing_ok=True)
            raise
        if undo:
            for marker in markers:
                marker.unlink(missing_ok=True)
        log("restored" if undo else f"profile update dns={dns_changed} pool={pool_changed} route={route_changed}")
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


def reload_if_needed(pid, force=False, running=lambda: True, on_attempt=lambda: None):
    stamp = ACTIVE.stat().st_mtime_ns
    before = read(ACTIVE)
    if (not prepare(before) and not force) or agent("status", pid) != "connected":
        return
    modify()
    snapshot = PROFILE.read_bytes()
    service = json.loads(snapshot)["networkConfig"]["serviceData"]
    if not matches(service, before):
        raise ValueError("Profile changed")
    if not running() or ACTIVE.stat().st_mtime_ns != stamp or agent("status", pid) != "connected":
        return
    if PROFILE.read_bytes() != snapshot:
        return
    on_attempt()
    agent("disconnect", pid)
    connected = False
    try:
        if not running():
            return
        agent("connect", pid)
        connected = True
        after = read(ACTIVE)
        if agent("status", pid) != "connected" or not matches(after, before):
            raise RuntimeError("Reload verification failed")
        log("reconnected, verified rules/DNS/observation/sniffing")
    except Exception:
        # Never overwrite a newer profile or redial after a manual disconnect.
        if not running() or PROFILE.read_bytes() != snapshot:
            raise
        if not force:
            modify(True)
        restored = read(PROFILE)["networkConfig"]["serviceData"]
        state = agent("status", pid)
        if state == "connected":
            agent("disconnect", pid)
        elif state != "disconnected" or connected:
            raise
        if running() and matches(read(PROFILE)["networkConfig"]["serviceData"], restored):
            agent("connect", pid)
            try:
                if agent("status", pid) != "connected" or not matches(read(ACTIVE), restored):
                    raise RuntimeError("Rollback verification failed")
            except Exception:
                if running() and agent("status", pid) == "connected":
                    agent("disconnect", pid)
                raise
            log("rollback verified")
        raise


TARGETS = {
    "google": "https://www.google.com/generate_204",
    "cloudflare": "https://www.cloudflare.com/cdn-cgi/trace",
    "chatgpt": "https://chatgpt.com/robots.txt",
    "youtube": "https://www.youtube.com/generate_204",
    "ace": "https://get-ace.vercel.app/robots.txt",
}


CONTROLS = {
    "domestic": "https://www.qq.com/robots.txt",
    "ip_only": "https://1.1.1.1/cdn-cgi/trace",
}


def probe(url, address=None):
    # Only the fixed public test destinations. No cookies, redirects or response bodies.
    curl = Path(os.environ["SystemRoot"]) / "System32/curl.exe"
    fmt = "%{http_code} %{time_namelookup} %{time_connect} %{time_appconnect} %{time_total} %{remote_ip}"
    override = ["--resolve", f"{urlsplit(url).hostname}:443:{address}"] if address else []
    try:
        result = subprocess.run(
            [str(curl), "-q", "--noproxy", "*", "-4", "-s", "-m", "6", "-o", "NUL",
             "-w", fmt, *override, url], capture_output=True, timeout=9,
            creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return "timeout"
    fields = result.stdout.decode("ascii").split()
    if len(fields) not in (5, 6):
        return "invalid"
    remote = fields.pop() if len(fields) == 6 else "-"
    code, *times = fields
    status = "curl" + str(result.returncode) if result.returncode else code
    return status + "/" + "/".join(str(round(float(t) * 1000)) for t in times) + "/" + remote


def check_tunnel(targets=None):
    targets = targets or TARGETS
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(targets)) as executor:
        return dict(zip(targets, executor.map(probe, targets.values())))


def reachable(sample):
    code = sample.split("/", 1)[0]
    return code.isdigit() and 100 <= int(code) <= 599


def compare_address(name, sample):
    """Keep SNI and certificate checks intact. Never change system DNS."""
    url = TARGETS[name]
    host = urlsplit(url).hostname
    conn = http.client.HTTPSConnection("1.1.1.1", timeout=4)
    try:
        conn.request("GET", f"/dns-query?name={host}&type=A",
                     headers={"Accept": "application/dns-json"})
        response = conn.getresponse()
        if response.status != 200:
            return f"doh-http-{response.status}"
        records = json.loads(response.read(65536)).get("Answer", [])
        ips = [str(ipaddress.IPv4Address(r["data"])) for r in records if r["type"] == 1]
        ips = [ip for ip in ips if ipaddress.ip_address(ip).is_global]
        if not ips:
            return "no-public-answer"
        original = sample.split("/")[-1]
        alternate = next((ip for ip in ips if ip != original), ips[0])
        return f"original-in-answer={original in ips} pinned={probe(url, alternate)}"
    except Exception as error:
        return type(error).__name__
    finally:
        conn.close()


def pool_snapshot():
    """Aggregate only known public proxy endpoints, never store the full socket list."""
    endpoints = {}
    for index, item in enumerate(read(ACTIVE)["outbounds"], 1):
        if item.get("protocol") != "vless":
            continue
        for server in item.get("settings", {}).get("vnext", []):
            endpoints[f"{server['address']}:{server['port']}"] = index
    command = Path(os.environ["SystemRoot"]) / "System32/netstat.exe"
    data = subprocess.run([str(command), "-an", "-p", "TCP"], capture_output=True,
                          timeout=4, creationflags=subprocess.CREATE_NO_WINDOW)
    counts = {}
    for line in data.stdout.decode("ascii", errors="ignore").splitlines():
        fields = line.split()
        if len(fields) < 4 or fields[2] not in endpoints:
            continue
        if fields[3] in ("ESTABLISHED", "SYN_SENT"):
            key = f"{endpoints[fields[2]]}:{fields[3]}"
            counts[key] = counts.get(key, 0) + 1
    return counts


def diagnostics(results, stamp):
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as workers:
        controls = workers.submit(check_tunnel, CONTROLS)
        tests = {k: workers.submit(compare_address, k, v)
                 for k, v in results.items() if not reachable(v)}
        try:
            log(f"pool sockets {pool_snapshot()}")
        except Exception as error:
            log(f"pool snapshot unavailable {type(error).__name__}")
        details = {k: f.result() for k, f in tests.items()}
        if ACTIVE.exists() and ACTIVE.stat().st_mtime_ns == stamp:
            log(f"controls {controls.result()} alternate {details}")


RETRIES = 3


class Recovery:
    def __init__(self):
        self.streaks = {}
        self.last = float("-inf")
        self.attempts = []
        self.healthy = 0
        self.reason = "monitoring"

    def failed(self, results, now):
        self.attempts = [t for t in self.attempts if now - t < 1800]
        # Count each site separately. Do not combine rotating failures.
        self.streaks = {name: self.streaks.get(name, 0) + 1
                        for name, value in results.items()
                        if value != "invalid" and not reachable(value)}
        if results.keys() == TARGETS.keys() and all(map(reachable, results.values())):
            self.healthy += 1
            if self.healthy >= 2:
                self.attempts.clear()
        else:
            self.healthy = 0
        self.reason = "retry"
        if sum(n > RETRIES for n in self.streaks.values()) < 2:
            return False
        cooldown = self.last + (300 if self.attempts else 60)
        budget = self.attempts[0] + 1800 if len(self.attempts) >= 3 else float("-inf")
        if now < max(cooldown, budget):
            cause = "budget" if budget > cooldown else "cooldown"
            self.reason = f"{cause} wait={max(cooldown, budget) - now:.1f}s"
            return False
        self.reason = "threshold"
        return True

    def record_attempt(self, now):
        self.attempts.append(now)
        self.last = now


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
    recovery = Recovery()
    switches = {}
    diagnostic = None
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    next_check = time.monotonic() + 15
    log("watching health + DoH")
    while running(500):
        try:
            if PROFILE.exists() and PROFILE.stat().st_mtime_ns != seen:
                modify()
                seen = PROFILE.stat().st_mtime_ns
            if not ACTIVE.exists():
                continue
            stamp = ACTIVE.stat().st_mtime_ns
            if stamp != loaded:
                switches.clear()
                log("session configuration loaded")
                recovery.streaks.clear()
                recovery.healthy = 0
                next_check = time.monotonic() + 15
                if prepare(read(ACTIVE)):
                    if not running(2000):
                        break
                    if ACTIVE.stat().st_mtime_ns != stamp or time.monotonic() - last_attempt < 60:
                        continue
                    last_attempt = time.monotonic()
                    reload_if_needed(pid, running=lambda: running(0))
                loaded = ACTIVE.stat().st_mtime_ns
                continue
            if time.monotonic() < next_check:
                continue
            next_check = time.monotonic() + 20
            if agent("status", pid) != "connected":
                recovery.streaks.clear()
                continue
            results = check_tunnel()
            log(f"probe status/dns/tcp/tls/total(ms)/ip {results}")
            if not running(0) or ACTIVE.stat().st_mtime_ns != stamp:
                log("probe discarded: session changed")
                continue
            reconnect = recovery.failed(results, time.monotonic())
            if any(n <= RETRIES for n in recovery.streaks.values()):
                next_check = min(next_check, time.monotonic() + 4)
            if recovery.streaks:
                log(f"outage streaks={recovery.streaks} reconnect={reconnect} reason={recovery.reason}")
                if not reconnect and (diagnostic is None or diagnostic.done()):
                    diagnostic = executor.submit(diagnostics, results, stamp)
            if not reconnect and (switches or recovery.streaks):
                switch_sites(switches, recovery.streaks, time.monotonic(), read(ACTIVE))
            if reconnect:
                log("incident pool=%s targets=%s" % (
                    len([o for o in read(ACTIVE)["outbounds"] if o["tag"].startswith("proxy-out")]),
                    len(results)))
                reload_if_needed(pid, force=True, running=lambda: running(0),
                                 on_attempt=lambda: recovery.record_attempt(time.monotonic()))
        except Exception as error:
            log(type(error).__name__)
            if not running(5000):
                break
    executor.shutdown(wait=False, cancel_futures=True)
    log("stopped")


if __name__ == "__main__":
    if sys.argv[1:] == ["undo"]:
        if PROFILE.exists():
            modify(True)
    elif len(sys.argv) == 3 and sys.argv[1] == "watch":
        watch(int(sys.argv[2]))
    else:
        raise SystemExit("usage: kiree_doh.py watch PID | undo")
