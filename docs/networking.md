# How Windows routes traffic through network adapters, TUN, and proxies

**English** · [简体中文](networking.zh-CN.md) · [Back to the README](../README.md)

How can Feishu receive meeting audio directly over Wi-Fi while Codex uses a proxy on the same computer? Two decisions determine the path.

1. **Windows selects an interface.** It sends each IP packet to an interface such as Wi-Fi, Ethernet, or TUN.
2. **Xray selects an outbound route.** For traffic that reaches Kiree’s TUN interface, Xray applies rules to connect directly, forward through a proxy server, or block the connection.

A connection can enter TUN and still reach its destination directly. A proxied connection can leave the computer through the same Wi-Fi adapter. To tell the paths apart, identify the destination of the traffic leaving the computer.

This guide uses Kiree’s Smart China mode with Companion on Windows. Other clients may use different rules. The diagram shows outbound traffic and omits routers and carrier networks.

## Three common paths

```mermaid
flowchart TD
    A["Application sends an IP packet"] --> W{"Windows selects an interface"}
    W -->|"Path 1"| N["Physical adapter"]
    W -->|"Paths 2 and 3"| T["TUN virtual interface"]
    T --> X{"Xray applies routing rules"}
    X -->|"Path 2 · Direct"| D["Connect to the destination"]
    X -->|"Path 3 · Proxy"| P["Connect to the proxy server"]
    X -->|"Block"| B["Stop forwarding"]
    D --> N
    P --> N
    N -->|"Paths 1 and 2"| S["Destination server"]
    N -->|"Path 3"| R["Remote proxy server"]
    R --> S
```

| Path | Who opens the outbound connection? | Destination as traffic leaves the computer | Remote proxy? |
|---|---|---|---|
| 1. Application connects directly | Application through Windows | Destination server | No |
| 2. Direct after TUN | Xray | Destination server | No |
| 3. Proxy after TUN | Xray | Proxy server, which forwards traffic to the destination | Yes |

Here, **direct** means the connection uses no remote proxy. A direct connection can reach a server abroad. A proxy can reach a server in mainland China. The route and the server’s location are separate questions.

## Adapters, IP addresses, and ports

A physical adapter exchanges data with the local network. A Wi-Fi adapter communicates with an access point by radio. An Ethernet adapter usually connects to a switch or router by cable. Windows exposes both physical adapters and software-created endpoints as network interfaces.

Consider a browser connecting to an HTTPS site over TCP. The addresses below are examples.

```text
Protocol   Local IP      Local port      Remote IP       Remote port
TCP        192.168.1.8   53142       →   203.0.113.20    443
```

- **IP addresses** identify the endpoints for routing. A computer can have several interfaces, each with multiple addresses.
- **Ports** distinguish conversations at an address. Windows typically assigns the browser a temporary port. The server listens on a known port.
- **Transport protocols** define how data travels. TCP provides a reliable, ordered byte stream. UDP sends individual datagrams and lets the application handle loss and delay. Meeting apps often use UDP and may switch to TCP.

Windows consults its **routing table**. It normally prefers the most specific matching destination prefix. For equally specific routes, it compares the combined route and interface metrics. Applications can also constrain the choice by binding to a source address or interface.

For example, a home network might have a route for `192.168.1.0/24` and a default IPv4 route for `0.0.0.0/0`. The printer at `192.168.1.30` matches both. The local route wins because it specifies more address bits. The default route handles destinations with no more specific match.

## How TUN receives packets

TUN is a virtual network interface that exchanges IP packets with a local program. Windows routes packets to the interface. In Kiree, Xray reads those packets, identifies the connection, applies routing rules, and returns response packets to Windows through TUN.

A TUN client typically installs routes that capture selected traffic. Applications can use this path without explicit proxy support. Local network exceptions, more specific routes, or an application’s interface selection can send some traffic elsewhere.

Xray also needs a route to its own proxy server. If the client repeatedly captures its own outbound packets, traffic can loop. Two active TUN clients may capture each other’s connections or compete for DNS queries. Check which interface owns each relevant route before changing settings.

## Why proxy settings and TUN can fail independently

A proxy forwards communication on an application’s behalf. Applications can contact a proxy explicitly, or TUN can deliver their packets to a local proxy engine.

| Mechanism | Where the application sends traffic first | Scope |
|---|---|---|
| Windows system proxy | Proxy address in Windows settings | Applications that honor those settings |
| Environment variables such as `HTTPS_PROXY` | Proxy address in the variable | Processes that inherit and use the variable |
| TUN | Usually the original destination IP | IP traffic Windows routes into TUN |

Suppose a process inherits `HTTPS_PROXY=http://127.0.0.1:7890`. The address `127.0.0.1` refers to the local computer. If Clash exits and nothing listens on port 7890, Windows may report “connection refused” before the request reaches the remote service. A browser using a different path can still work.

Companion clears proxy variables only for processes it launches. An existing Codex process keeps its own environment. The port above is illustrative.

## How DNS affects routing

Applications usually start with a domain name such as `chatgpt.com`. DNS translates the name into one or more IP addresses. A content delivery network (CDN) may return different addresses depending on location and load.

For an HTTPS connection with a visible hostname, the managed Smart China profile works as follows.

1. The application obtains an IP address and connects. Windows decides whether the packets enter TUN.
2. For traffic entering TUN, Xray can inspect the visible hostname in the TLS handshake. This is called sniffing. It does not require decrypting page content.
3. With `routeOnly=false`, Xray can use the detected hostname as the actual destination. This can correct a connection that started with a wrong address.
4. With `IPOnDemand`, Xray resolves the hostname when a rule needs an IP address. Mainland Chinese and private addresses can then match the direct rule. The default rule sends remaining eligible traffic to the proxy pool.

These settings work together. If Xray replaces the target with a hostname but has no address when it evaluates an IP rule, a request can miss the direct rule and reach the default proxy route.

**DNS over HTTPS (DoH)** protects queries and responses in transit between the client and resolver. The resolver can still return an incorrect answer. Applications may also use their own resolvers. Clearing the cache discards old answers, but the same problem can recur on the next lookup.

Hostname correction requires a detectable name and a connection that reaches TUN. An IP-only connection or a hidden hostname can prevent correction. For UDP audio and video, check the media engine’s connection statistics.

## How Feishu selects a meeting interface

In a local test, Feishu bound UDP ports on Wi-Fi, Kiree TUN, and other virtual interfaces. A binding shows that the application can use the interface. It does not establish which interface carries media.

The process that loaded the real-time communication (RTC) engine was `Feishu.exe`. Its log recorded the selected connection and the number of Real-time Transport Protocol (RTP) packets received.

Two consecutive samples for the same Wi-Fi UDP port showed the receive counter rising from 35,553 to 35,654 packets. Together with the selected connection record, the increase supports the conclusion that **the observed media stream arrived over Wi-Fi**. The TUN bindings alone gave no evidence of media reception.

The samples do not establish the remote server’s location, the path used for outgoing speech or screen sharing, or the route of a future meeting. The app can switch interfaces as network conditions change.

## Check the path

Choose a read-only PowerShell command based on the question you need to answer.

| Question | Command | Evidence |
|---|---|---|
| Which interfaces have IPv4 addresses? | `Get-NetIPAddress -AddressFamily IPv4` | Interface names, indexes, and local addresses |
| Which IPv4 routes exist? | `route print -4` | Destination prefixes, next hops, interfaces, and metrics |
| Which route would Windows normally choose? | `Find-NetRoute -RemoteIPAddress 1.1.1.1` | Expected source address and interface. Substitute the target IP. |
| Which process owns a TCP connection? | `Get-NetTCPConnection -State Established` | Local and remote addresses and process ID |
| Which process bound a UDP port? | `Get-NetUDPEndpoint` | Local address, port, and process ID. No media counters. |
| Which DNS answers are cached? | `Get-DnsClientCache` | Names, records, and remaining lifetime. The cache alone cannot identify the resolver. |

Run `python tests/app_routes.py` from the repository root to inspect WeChat, Feishu, and the meeting engine. For local analysis only, add `--verbose` to see addresses and counters. Check that log samples are current and compare RTP counters for the same interface and port. Without fresh samples, the result is inconclusive.

| Output | Interpretation |
|---|---|
| `physical` | The app uses a source address on a physical adapter. |
| `TUN/direct-match` | Xray has a simultaneous physical connection to the same IP and port. This supports a direct route but cannot uniquely identify the session. |
| `unconfirmed` | The available evidence cannot establish the outbound path. A fresh DNS lookup may have changed the destination. |
| `CN` or `outside-CN` | Kiree’s local GeoIP classification of the target address. It cannot prove the route or physical server location. |
| `NOT OBSERVED` | No matching TCP connection appeared in the snapshot. Check UDP bindings and media statistics separately. |

The script tries to read send and receive counters from local Feishu RTC logs. A binding without matching counters leaves the media path unverified. Shared Feishu processes can also carry chat traffic.

**Check service functionality separately.** An HTTP 401 response to an unauthenticated request shows that a server answered. It does not confirm valid credentials, successful Codex inference, or a stable long-lived connection. Test the operation that originally failed.

## References

- [Microsoft Learn · Windows route command](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/route_ws2008) covers routing table fields and route selection.
- [Linux kernel documentation · TUN/TAP](https://docs.kernel.org/networking/tuntap.html) describes the general exchange of IP packets between a network stack and a user program. Windows implementation details differ.
- [Xray inbound configuration](https://xtls.github.io/config/inbound.html) and [routing configuration](https://xtls.github.io/config/routing.html) explain sniffing, destination replacement, and name resolution.
- [IETF RFC 8484 · DNS over HTTPS](https://www.rfc-editor.org/rfc/rfc8484.html) specifies how to carry DNS messages over HTTPS.
