#!/usr/bin/env python3
"""Build report.pdf from results/ (HTML + SVG diagrams, printed by headless Chrome)."""
import html
import json
import os
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results")
BLUE, ORANGE, GREY = "#2563eb", "#ea580c", "#64748b"


def read(name):
    with open(os.path.join(OUT, name)) as f:
        return f.read()


def text(x, y, s, size=12, anchor="middle", color="#0f172a", bold=False):
    weight = ' font-weight="bold"' if bold else ""
    return f'<text paint-order="stroke" stroke="#fff" stroke-width="3" x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" fill="{color}"{weight}>{html.escape(s)}</text>'


def box(x, y, w, h, title, sub="", color=BLUE):
    s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="#fff" stroke="{color}" stroke-width="1.5"/>'
    s += text(x + w / 2, y + (h / 2 - 3 if sub else h / 2 + 4), title, 12, bold=True)
    return s + (text(x + w / 2, y + h / 2 + 13, sub, 10, color=GREY) if sub else "")


def arrow(x1, y1, x2, y2, color=GREY, width=1.3):
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{width}" '
            f'marker-end="url(#a{color[1:]})"/>')


def svg(w, h, body):
    marks = "".join(
        f'<marker id="a{c[1:]}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
        f'<path d="M0 0L10 5L0 10z" fill="{c}"/></marker>' for c in (BLUE, ORANGE, GREY))
    return f'<svg viewBox="0 0 {w} {h}" width="100%" xmlns="http://www.w3.org/2000/svg"><defs>{marks}</defs>{body}</svg>'


def architecture():
    b = box(10, 70, 110, 50, "Client", "curl / browser / ab")
    b += box(180, 70, 120, 50, "Listening socket", "accept()")
    b += box(360, 70, 120, 50, "Thread", "one per connection")
    b += box(540, 10, 130, 45, "1. Read", "until blank line")
    b += box(540, 75, 130, 45, "2. Parse + check", "bad -> 400")
    b += box(540, 140, 130, 45, "3. Find file", "missing -> 404")
    b += box(360, 140, 120, 45, "4. Send", "200 + headers")
    b += arrow(120, 95, 180, 95) + arrow(300, 95, 360, 95) + arrow(480, 85, 540, 35)
    b += arrow(605, 55, 605, 75) + arrow(605, 120, 605, 140) + arrow(540, 163, 480, 163)
    b += arrow(420, 140, 420, 120, BLUE) + text(412, 134, "keep-alive: wait for next request", 10, "end", BLUE)
    return svg(680, 195, b)


def timeline(x0, title, steps, total, color):
    """Client/server sequence diagram; each step is (label, rtt_start)."""
    s = text(x0 + 140, 16, title, 13, bold=True)
    s += text(x0 + 40, 36, "client", 11) + text(x0 + 240, 36, "server", 11)
    height = 46 + total * 46
    for x in (x0 + 40, x0 + 240):
        s += f'<line x1="{x}" y1="44" x2="{x}" y2="{height}" stroke="#cbd5e1"/>'
    for i, (req, res) in enumerate(steps):
        y = 50 + i * 46
        s += arrow(x0 + 40, y, x0 + 240, y + 20, color) + text(x0 + 140, y + 6, req, 10)
        s += arrow(x0 + 240, y + 22, x0 + 40, y + 42, color) + text(x0 + 140, y + 40, res, 10)
        s += text(x0 + 32, y + 26, "1 RTT", 9, "end", GREY)
    return s


def sequences():
    off = [("SYN", "SYN-ACK"), ("GET /", "page, then close"), ("SYN", "SYN-ACK"),
           ("GET /style.css", "file, then close")]
    on = [("SYN", "SYN-ACK"), ("GET /", "page"), ("GET /style.css", "file")]
    return svg(680, 240, timeline(20, "Non-persistent: 2 RTT per object", off, 4, ORANGE)
               + timeline(360, "Persistent: 1 RTT per extra object", on, 4, BLUE))


def bars(title, rows, unit):
    """rows: (group, value_on, value_off)."""
    top = max(max(a, b) for _, a, b in rows)
    s = text(10, 16, title, 13, "start", bold=True)
    s += f'<rect x="430" y="6" width="11" height="11" fill="{BLUE}"/>' + text(447, 16, "keep-alive on", 11, "start")
    s += f'<rect x="545" y="6" width="11" height="11" fill="{ORANGE}"/>' + text(562, 16, "off", 11, "start")
    y = 34
    for group, on, off in rows:
        s += text(190, y + 20, group, 11, "end")
        for value, color, dy in ((on, BLUE, 0), (off, ORANGE, 17)):
            w = 400 * value / top
            s += f'<rect x="200" y="{y + dy}" width="{w}" height="15" rx="2" fill="{color}"/>'
            s += text(206 + w, y + dy + 12, f"{value:,.0f} {unit}", 10, "start")
        y += 46
    return svg(680, y, s)


def protocols():
    s = text(10, 16, "HTTP/1.1: one request at a time per connection (browsers open ~6)", 12, "start", bold=True)
    for i, name in enumerate(["GET a", "a ......", "GET b", "b ......", "GET c", "c ......"]):
        s += box(10 + i * 110, 28, 100, 30, name, color=ORANGE if i % 2 == 0 else GREY)
    s += text(10, 86, "HTTP/2: many streams interleaved as binary frames on one connection", 12, "start", bold=True)
    for i, name in enumerate(["H a", "H b", "H c", "D b", "D a", "D c", "D b", "D a"]):
        s += box(10 + i * 83, 98, 75, 30, name, color=(BLUE, ORANGE, GREY)["abc".index(name[-1])])
    s += text(10, 146, "H = headers frame, D = data frame, letter = which request", 10, "start", GREY)
    return svg(680, 152, s)


def table(head, rows):
    cells = lambda tag, row: "".join(f"<{tag}>{html.escape(str(c))}</{tag}>" for c in row)
    return (f"<table><tr>{cells('th', head)}</tr>"
            + "".join(f"<tr>{cells('td', r)}</tr>" for r in rows) + "</table>")


def pre(s):
    return f"<pre>{html.escape(s.strip())}</pre>"


def excerpt(name, start=("$", ">", "<", "* Re-using", "* Connection", "* shutting")):
    return pre("\n".join(l for l in read(name).splitlines() if l.startswith(start) and l.strip() not in (">", "<")))


def main():
    data = json.loads(read("results.json"))
    rtt = data["rtt_ms"]
    load = {(r["client"], r["keep_alive"]): r for r in data["load"]}
    clients = list(dict.fromkeys(r["client"] for r in data["load"]))
    ab = {(r["path"], r["keep_alive"]): r for r in data["ab"]}
    paths = list(dict.fromkeys(r["path"] for r in data["ab"]))
    seq_on, seq_off = load[clients[0], "on"], load[clients[0], "off"]

    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>HTTP web server report</title><style>
@page {{ size: A4; margin: 16mm; }}
body {{ font: 11pt/1.45 system-ui, sans-serif; color: #0f172a; }}
h1 {{ font-size: 20pt; margin: 0 0 4px; }} h2 {{ font-size: 14pt; border-bottom: 2px solid {BLUE}; margin-top: 22px; }}
h2, h3 {{ break-after: avoid; }} svg, table, pre, img, figure {{ break-inside: avoid; }}
table {{ border-collapse: collapse; width: 100%; font-size: 10pt; }}
th, td {{ border: 1px solid #cbd5e1; padding: 4px 8px; text-align: left; }} th {{ background: #eff6ff; }}
pre {{ background: #f1f5f9; padding: 8px 10px; font-size: 8.5pt; border-radius: 6px; white-space: pre-wrap; }}
code {{ background: #f1f5f9; padding: 0 3px; }} img {{ width: 55%; border: 1px solid #cbd5e1; }}
</style></head><body>
<h1>Building a web server from TCP sockets</h1>
<p>A static-file HTTP/1.1 server written in Python with the standard library only, then measured with keep-alive on and off.</p>

<h2>0. Summary</h2>
<ul>
<li>Server supports <b>GET</b>, <b>HEAD</b>, status <b>200 / 400 / 404</b> and keep-alive; 10 automated tests.</li>
<li>Page with 30 images, one connection at a time: keep-alive cuts <b>{seq_off['connections']} TCP connections to {seq_on['connections']}</b>
and load time from <b>{seq_off['ms']} ms to {seq_on['ms']} ms</b> (RTT = {rtt} ms).</li>
</ul>

<h2>1. HTTP messages</h2>
<p>HTTP is a text request/response protocol on top of TCP. Each message is a start line, header lines, an empty line (CRLF), then an optional body.</p>
{table(["Part", "Request", "Response"], [
    ["Start line", "GET /style.css HTTP/1.1  (method, path, version)", "HTTP/1.1 200 OK  (version, code, reason)"],
    ["Headers", "Host, User-Agent, Accept, Connection", "Date, Server, Content-Type, Content-Length, Connection, Keep-Alive"],
    ["Body", "none for GET/HEAD", "the file (no body for HEAD)"]])}
<h3>Status codes used</h3>
{table(["Code", "Meaning", "When this server sends it"], [
    ["200 OK", "success", "file found"],
    ["400 Bad Request", "server cannot understand the request",
     "bad request line or header, missing Host in HTTP/1.1, unsupported method/version, a line over 8 KB, over 100 headers, bad Content-Length"],
    ["404 Not Found", "no such resource", "file missing, or path tries to leave the web folder (/../)"]])}
<p>Other common codes (not implemented): 301 moved, 304 not modified, 403 forbidden, 500 server error, 501 not implemented.
Strictly, RFC 9110 suggests 501 for an unknown method; the assignment limits us to 200/400/404, so we answer 400.</p>

<h2>2. How the server works</h2>
{architecture()}
<p><code>Content-Length</code> tells the client where each response ends, which is what makes reusing a connection possible.
An idle connection is closed after 5 s.</p>

<h2>3. Persistent vs. non-persistent connections</h2>
<p>RTT (round-trip time) is the time for a small packet to go to the server and back. Opening a TCP connection costs 1 RTT
before any request can be sent. HTTP/1.0 is non-persistent by default; HTTP/1.1 is persistent unless one side sends
<code>Connection: close</code>.</p>
{sequences()}
<p><b>Formula</b> (small files, one at a time, no pipelining), for the HTML page plus N = 31 objects:</p>
{table(["Mode", "Time", f"Predicted (RTT = {rtt} ms)", "Measured"], [
    ["Non-persistent", "2 RTT x (N + 1) = 64 RTT", f"{64 * rtt} ms", f"{seq_off['ms']} ms"],
    ["Persistent", "1 RTT handshake + (N + 1) RTT = 33 RTT", f"{33 * rtt} ms", f"{seq_on['ms']} ms"]])}
<p>Transmission time is almost zero here because everything runs on one machine.</p>

<h2>4. Tests with curl</h2>
<h3>Two requests, one connection (note "Re-using existing connection")</h3>{excerpt("curl_get_two_requests.txt")}
<h3>HEAD: headers only</h3>{excerpt("curl_head.txt")}
<h3>404</h3>{excerpt("curl_404.txt")}
<h3>400 (unsupported method), connection is closed</h3>{excerpt("curl_400.txt")}

<h2>5. Browser test</h2>
<p>The test page (30 generated PNG images + CSS) loaded in headless Google Chrome from this server:</p>
<img src="file://{OUT}/browser.png" alt="test page">

<h2>6. Keep-alive on vs. off</h2>
<h3>Setup</h3>
<p>Client and server run in a private Linux network namespace. <code>tc netem</code> delays each packet {rtt // 2} ms, giving
RTT = {rtt} ms. Packets are recorded with <code>dumpcap</code> (Wireshark's capture engine). Connections = number of SYN packets;
load time = first SYN to last data packet. One run per case.</p>
{table(["Client", "Keep-alive", "TCP connections", "Packets", "Load time (ms)"],
       [[r["client"], r["keep_alive"], r["connections"], r["packets"], r["ms"]] for r in data["load"]])}
{bars("TCP connections opened", [(c, load[c, "on"]["connections"], load[c, "off"]["connections"]) for c in clients], "")}
{bars("Page load time", [(c, load[c, "on"]["ms"], load[c, "off"]["ms"]) for c in clients], "ms")}
<h3>Looking at the captures in Wireshark</h3>
<p>Open any <code>results/*.pcap</code> file. Useful display filters (if HTTP is not decoded on port 8080: right-click, Decode As, HTTP):</p>
{table(["Filter", "Shows"], [
    ["tcp.flags.syn == 1 && tcp.flags.ack == 0", "one line per new TCP connection"],
    ["http.request", "every GET"], ["http.response.code", "every response"],
    ["tcp.stream eq 0", "everything on the first connection"]])}

<h2>7. Load test with ab (ApacheBench)</h2>
<p><code>ab -n 300 -c 10</code> (add <code>-k</code> for keep-alive), same {rtt} ms RTT, 0 failed requests in all runs.
ab fetches one URL repeatedly, so it measures request throughput; section 6 measures the full page.</p>
{table(["URL", "Keep-alive", "Requests/s", "Time per request (ms)", "Reused requests"],
       [[r["path"], r["keep_alive"], r["rps"], r["ms_per_request"], r["kept_alive"]] for r in data["ab"]])}
{bars("Requests per second (10 concurrent)", [(p, ab[p, "on"]["rps"], ab[p, "off"]["rps"]) for p in paths], "req/s")}
<p>Without keep-alive a request costs about 2 RTT; with it about 1 RTT, so throughput nearly doubles.</p>

<h2>8. HTTP/1.1 vs. HTTP/2</h2>
{protocols()}
{table(["", "HTTP/1.1", "HTTP/2"], [
    ["Format", "text", "binary frames"],
    ["Concurrency", "one response at a time per connection (head-of-line blocking)", "multiplexed streams on one connection"],
    ["Headers", "repeated as plain text", "compressed with HPACK"],
    ["Priority / push", "none", "stream priority, server push (now little used)"],
    ["Still limited by", "number of connections", "TCP head-of-line blocking (HTTP/3 on QUIC fixes this)"]])}
<p>Methods, status codes and headers mean the same in both. This project implements HTTP/1.1 only.</p>

<h2>9. Limits and how to reproduce</h2>
<p>Teaching server: whole file read into memory, no TLS, no caching, no chunked request bodies, one thread per connection
with no upper bound. Do not expose it to the internet.</p>
<pre>python3 server.py                       # then open http://127.0.0.1:8080
python3 -m unittest discover -s tests   # tests
unshare -Urn python3 experiment.py      # measurements (Linux)
python3 make_report.py                  # rebuild this PDF</pre>
<p>References: Kurose &amp; Ross, <i>Computer Networking: A Top-Down Approach</i>, 8th ed., §2.2, §2.7; RFC 9110; RFC 9112; Wireshark Lab: HTTP.</p>
</body></html>"""

    with tempfile.TemporaryDirectory() as tmp:
        source = os.path.join(tmp, "report.html")
        with open(source, "w") as f:
            f.write(page)
        subprocess.run(["google-chrome", "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        "--allow-file-access-from-files", f"--user-data-dir={tmp}/profile",
                        f"--print-to-pdf={os.path.join(HERE, 'report.pdf')}", "file://" + source],
                       check=True, capture_output=True, timeout=90)
    print("wrote report.pdf")


if __name__ == "__main__":
    main()
