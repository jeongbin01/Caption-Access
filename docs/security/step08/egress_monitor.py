"""STEP 08 egress monitor: records every new socket peer in this container's network namespace.

Run inside the E2E container while a real AI job is processed:
    python egress_monitor.py <out.jsonl> <max_seconds>
Stops after max_seconds or when /tmp/egress-monitor.stop exists. Each new peer is written once
with its first-seen time and owning process. Private (Docker network) and loopback peers are
kept as "internal"; anything else is "external". DNS to Docker's resolver (127.0.0.11:53) is
expected for service names (postgres, redis) and is reported but not judged on its own.
"""

import ipaddress
import json
import os
import sys
import time
from pathlib import Path


def peers() -> dict[str, str]:
    out = {}
    for name, v6 in (("tcp", False), ("tcp6", True), ("udp", False), ("udp6", True)):
        for line in Path(f"/proc/net/{name}").read_text().splitlines()[1:]:
            cols = line.split()
            hexip, port = cols[2].split(":")
            if int(port, 16) == 0:
                continue
            raw = bytes.fromhex(hexip)
            if v6:
                raw = b"".join(raw[i : i + 4][::-1] for i in range(0, 16, 4))
                ip = ipaddress.IPv6Address(raw)
                ip = ip.ipv4_mapped or ip
            else:
                ip = ipaddress.IPv4Address(raw[::-1])
            out[f"{name}:{ip}:{int(port, 16)}"] = cols[9]
    return out


def owner(inode: str) -> str:
    target = f"socket:[{inode}]"
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            for fd in os.listdir(f"/proc/{pid}/fd"):
                if os.readlink(f"/proc/{pid}/fd/{fd}") == target:
                    cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\x00", b" ").decode(errors="replace")
                    return f"{pid} {cmd[:100]}"
        except OSError:
            continue
    return "?"


def main() -> None:
    out, limit = Path(sys.argv[1]), float(sys.argv[2])
    start = time.time()
    seen: set[str] = set(peers())
    with out.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"event": "start", "baseline": len(seen), "t": time.strftime("%H:%M:%S")}) + "\n")
        while time.time() - start < limit and not Path("/tmp/egress-monitor.stop").exists():
            for key, inode in peers().items():
                if key in seen:
                    continue
                seen.add(key)
                ip = ipaddress.ip_address(key.split(":")[1])
                kind = "internal" if (ip.is_private or ip.is_loopback) else "external"
                f.write(json.dumps({"t": round(time.time() - start, 1), "peer": key, "kind": kind, "owner": owner(inode)}) + "\n")
                f.flush()
            time.sleep(0.1)
        f.write(json.dumps({"event": "stop", "seconds": round(time.time() - start)}) + "\n")


if __name__ == "__main__":
    main()
