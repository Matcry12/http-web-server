#!/usr/bin/env python3
"""Measure keep-alive on vs off and capture the packets.

Run:  unshare -Urn python3 experiment.py
This gives a private loopback interface (no sudo) where we add 25 ms of delay each
way (RTT = 50 ms) and record every packet with dumpcap (the capture engine of Wireshark).
"""
import http.client
import json
import os
import queue
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results")
PORT = 8080
URL = f"http://127.0.0.1:{PORT}"
RTT_MS = 50
OBJECTS = ["/style.css"] + [f"/images/img{i:02}.png" for i in range(1, 31)]


def sh(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw).stdout


class Server:
    def __init__(self, keep_alive, log=None):
        self.args = [] if keep_alive else ["--no-keep-alive"]
        self.log = log

    def __enter__(self):
        self.out = open(self.log, "w") if self.log else subprocess.DEVNULL
        self.proc = subprocess.Popen([sys.executable, os.path.join(HERE, "server.py"), "--port", str(PORT), *self.args],
                                     stdout=self.out)
        time.sleep(0.5)

    def __exit__(self, *exc):
        self.proc.terminate()
        self.proc.wait()
        if self.log:
            self.out.close()
            with open(self.log) as f:                 # keep local paths out of the log
                clean = f.read().replace(HERE + "/", "")
            with open(self.log, "w") as f:
                f.write(clean)


class Capture:
    def __init__(self, name):
        self.path = os.path.join(OUT, name + ".pcap")

    def __enter__(self):
        self.proc = subprocess.Popen(["dumpcap", "-q", "-P", "-i", "lo", "-f", f"tcp port {PORT}", "-w", self.path],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1)
        return self

    def __exit__(self, *exc):
        time.sleep(1)
        self.proc.terminate()
        self.proc.wait()
        os.chmod(self.path, 0o644)

    def stats(self):
        """Parse the pcap: connections opened, packets, time from first to last data packet."""
        with open(self.path, "rb") as f:
            raw = f.read()
        order = "<" if raw[:4] in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1") else ">"
        unit = 1e9 if raw[:4] in (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d") else 1e6
        pos, packets, syns, start, last = 24, 0, 0, None, 0.0
        while pos < len(raw):
            sec, usec, length, _ = struct.unpack_from(order + "IIII", raw, pos)
            frame = raw[pos + 16:pos + 16 + length]
            pos += 16 + length
            ip = frame[14:]                              # skip Ethernet header
            tcp = ip[(ip[0] & 15) * 4:]                  # skip IP header
            payload = int.from_bytes(ip[2:4], "big") - (ip[0] & 15) * 4 - (tcp[12] >> 4) * 4
            now = sec + usec / unit
            start = now if start is None else start
            last = now if payload > 0 else last
            packets += 1
            syns += tcp[13] & 0x12 == 0x02               # SYN without ACK = new connection
        return {"connections": syns, "packets": packets, "ms": round((last - start) * 1000)}


def python_load(workers):
    """Fetch the HTML, then the 31 objects using `workers` parallel connections.
    http.client reuses a connection while the server keeps it open."""
    def fetch(conn, path):
        conn.request("GET", path)
        conn.getresponse().read()

    first = http.client.HTTPConnection("127.0.0.1", PORT)
    start = time.perf_counter()
    fetch(first, "/")
    jobs = queue.Queue()
    for path in OBJECTS:
        jobs.put(path)

    def work(conn):
        while True:
            try:
                path = jobs.get_nowait()
            except queue.Empty:
                return conn.close()
            fetch(conn, path)

    conns = [first] + [http.client.HTTPConnection("127.0.0.1", PORT) for _ in range(workers - 1)]
    threads = [threading.Thread(target=work, args=(c,)) for c in conns]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return (time.perf_counter() - start) * 1000


def chrome_load():
    with tempfile.TemporaryDirectory() as profile:
        sh(["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", "--no-proxy-server",
            "--disable-background-networking", f"--user-data-dir={profile}",
            f"--screenshot={os.path.join(OUT, 'browser.png')}", "--window-size=700,780", URL + "/"], timeout=90)


def run_ab(path, keep_alive_client):
    cmd = ["ab", "-n", "300", "-c", "10"] + (["-k"] if keep_alive_client else []) + [URL + path]
    text = sh(cmd)

    def num(label):
        m = re.search(label + r":\s+([\d.]+)", text)
        return float(m.group(1)) if m else 0

    return text, {"rps": num("Requests per second"), "ms_per_request": num("Time per request"),
                  "failed": int(num("Failed requests")), "kept_alive": int(num("Keep-Alive requests"))}


def curl_logs():
    cmds = {
        "get_two_requests": ["curl", "-v", "-o", "/dev/null", "-o", "/dev/null", URL + "/", URL + "/style.css"],
        "head": ["curl", "-v", "-I", URL + "/"],
        "404": ["curl", "-v", URL + "/missing.html"],
        "400": ["curl", "-v", "-X", "DELETE", URL + "/"],
    }
    for name, cmd in cmds.items():
        r = subprocess.run(cmd[:1] + ["--noproxy", "*", "-sS"] + cmd[1:], capture_output=True, text=True)
        with open(os.path.join(OUT, f"curl_{name}.txt"), "w") as f:
            f.write("$ " + " ".join(cmd) + "\n" + r.stderr + r.stdout)


def main():
    os.makedirs(OUT, exist_ok=True)
    sh(["ip", "link", "set", "lo", "up"])
    with Server(True, os.path.join(OUT, "server_log.txt")):
        curl_logs()
    with Server(False):
        curl = ["curl", "-v", "-o", "/dev/null", "-o", "/dev/null", URL + "/", URL + "/style.css"]
        r = subprocess.run([curl[0], "--noproxy", "*", "-sS"] + curl[1:], capture_output=True, text=True)
        with open(os.path.join(OUT, "curl_keepalive_off.txt"), "w") as f:
            f.write("$ " + " ".join(curl) + "\n" + r.stderr)
    sh(["tc", "qdisc", "add", "dev", "lo", "root", "netem", "delay", f"{RTT_MS // 2}ms"])

    results = {"rtt_ms": RTT_MS, "load": [], "ab": []}
    for label, load in [("1 connection at a time", lambda: python_load(1)),
                        ("6 parallel connections", lambda: python_load(6)),
                        ("Google Chrome (headless)", chrome_load)]:
        for keep in (True, False):
            mode = "on" if keep else "off"
            slug = {"1": "sequential", "6": "parallel6", "Google": "chrome"}[label.split()[0]]
            with Server(keep), Capture(f"{slug}_keepalive_{mode}") as cap:
                load()
            row = {"client": label, "keep_alive": mode, **cap.stats()}
            results["load"].append(row)
            print(row, flush=True)

    raw = []
    with Server(True):
        for path in ("/", "/images/img01.png"):
            for keep in (False, True):
                text, row = run_ab(path, keep)
                raw.append(text)
                results["ab"].append({"path": path, "keep_alive": "on" if keep else "off", **row})
                print(results["ab"][-1], flush=True)
    with open(os.path.join(OUT, "ab.txt"), "w") as f:
        f.write("\n\n".join(raw))
    with open(os.path.join(OUT, "results.json"), "w") as f:
        json.dump(results, f, indent=2)


if __name__ == "__main__":
    main()
