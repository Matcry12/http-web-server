#!/usr/bin/env python3
"""Build explain.pdf: the idea behind server.py, then its real code step by step."""
import html
import inspect
import io
import json
import keyword
import os
import subprocess
import tempfile
import tokenize

import server
from make_report import BLUE, arrow, bars, box, excerpt, pre, sequences, svg, table, text

HERE = os.path.dirname(os.path.abspath(__file__))


COLORS = {"keyword": "#7c3aed", "function": "#2563eb", "string": "#15803d", "number": "#c2410c",
          "comment": "#64748b"}


def highlight(source):
    """Wrap keywords, function names, strings, numbers and comments in coloured spans."""
    starts = [0]
    for line in source.splitlines(True):
        starts.append(starts[-1] + len(line))
    offset = lambda position: starts[position[0] - 1] + position[1]

    out, done, depth, string_start = "", 0, 0, 0
    tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    for i, token in enumerate(tokens):
        name = tokenize.tok_name[token.type]
        kind, begin, end = None, offset(token.start), offset(token.end)
        if name == "FSTRING_START":
            string_start = begin if depth == 0 else string_start
            depth += 1
            continue
        if name == "FSTRING_END":
            depth -= 1
            kind, begin = ("string", string_start) if depth == 0 else (None, begin)
        elif depth:
            continue                                  # colour a whole f-string as one string
        elif name == "NAME" and keyword.iskeyword(token.string):
            kind = "keyword"
        elif name == "NAME" and i + 1 < len(tokens) and tokens[i + 1].string == "(":
            kind = "function"                         # a definition or a call
        elif name in ("STRING", "NUMBER", "COMMENT"):
            kind = name.lower()
        if kind:
            bold = ";font-weight:bold" if kind == "function" else ""
            out += (html.escape(source[done:begin]) + f'<span style="color:{COLORS[kind]}{bold}">'
                    + html.escape(source[begin:end]) + "</span>")
            done = end
    return out + html.escape(source[done:])


def legend():
    names = {"function": "function", "keyword": "Python keyword", "string": "text (string)",
             "number": "number", "comment": "comment"}
    return "<p>Colours in the code: " + " &nbsp; ".join(
        f'<b style="color:{COLORS[kind]}">&#9632; {label}</b>' for kind, label in names.items()) + "</p>"


def code(function):
    """The function's source, taken from server.py so the PDF never goes stale."""
    return f"<pre>{highlight(inspect.getsource(function).strip())}</pre>"


def bullets(*items):
    return "<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>"


def flow():
    steps = [("1. Open port", "accept()"), ("2. Read + check", "bad: 400"), ("3. Find file", "none: 404"),
             ("4. Reply", "sendall()"), ("5. Repeat?", "keep-alive")]
    b = ""
    for i, (title, sub) in enumerate(steps):
        b += box(5 + i * 137, 10, 112, 50, title, sub)
        if i:
            b += arrow(i * 137 - 20, 35, 5 + i * 137, 35)
    # keep-alive loop from step 5 back to step 2
    b += f'<path d="M609 60V88H198" fill="none" stroke="{BLUE}" stroke-width="1.3"/>'
    b += arrow(198, 88, 198, 60, BLUE) + text(403, 104, "yes: same connection, next request", 11, color=BLUE)
    return svg(680, 112, b)


def line_of(text):
    """Line number in server.py of the first line containing `text`."""
    lines = inspect.getsource(server).splitlines()
    return next(n for n, line in enumerate(lines, 1) if text in line)


def snippet(*texts):
    """Only the lines of server.py we are talking about, with their line numbers."""
    lines = inspect.getsource(server).splitlines()
    picked = [line_of(t) for t in texts]
    return "<pre>" + "\n".join(
        f'<span style="color:#94a3b8">{n:>4}</span>  ' + highlight(lines[n - 1].strip()) for n in picked) + "</pre>"


def shot(name, caption):
    return (f'<figure style="margin:8px 0;break-inside:avoid"><img src="file://{HERE}/results/{name}.png" '
            f'style="width:100%"><figcaption style="font-size:9pt;color:#64748b">{caption}</figcaption></figure>')


def main():
    with open(os.path.join(HERE, "results", "results.json")) as f:
        results = json.load(f)
    with open(os.path.join(HERE, "results", "ab_localhost.json")) as f:
        local = json.load(f)
    by = {(r["path"], r["keep_alive"]): r for r in local["runs"]}
    local_paths = list(dict.fromkeys(r["path"] for r in local["runs"]))
    rows = {(r["client"], r["keep_alive"]): r for r in results["load"]}
    chrome = {m: rows["Google Chrome (headless)", m] for m in ("on", "off")}
    seq = {m: rows["1 connection at a time", m] for m in ("on", "off")}
    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>How our web server works</title><style>
@page {{ size: A4; margin: 16mm; }}
body {{ font: 11pt/1.45 system-ui, sans-serif; color: #0f172a; }}
h1 {{ font-size: 20pt; margin: 0 0 4px; }} h2 {{ font-size: 14pt; border-bottom: 2px solid {BLUE}; margin-top: 22px; }}
h2, h3 {{ break-after: avoid; }} svg, table, pre {{ break-inside: avoid; }}
table {{ border-collapse: collapse; width: 100%; font-size: 10pt; }}
th, td {{ border: 1px solid #cbd5e1; padding: 4px 8px; text-align: left; }} th {{ background: #eff6ff; }}
pre {{ background: #f1f5f9; padding: 8px 10px; font-size: 8pt; border-radius: 6px; white-space: pre-wrap; }}
code {{ background: #eff6ff; color: #2563eb; padding: 0 3px; }}
</style></head><body>
<h1>HTTP and building a web server from scratch</h1>
<p style="font-size:14pt;color:#2563eb;margin:0">Parts 4 to 7: web server, keep-alive, Wireshark, ab</p>
<p>Requirement 4: a web server on TCP sockets, no framework, serving static files with GET/HEAD and status 200/400/404.</p>

<h2>The idea</h2>
<p><b>HTTP is just text sent over a TCP connection.</b> So a web server only has to read text, understand it, and send text
(plus the file) back. TCP delivers the bytes reliably and in order; everything about HTTP is our own code.</p>
{flow()}
<h3>One request and its reply</h3>
{pre('''Browser sends:                      Server answers:
GET /style.css HTTP/1.1             HTTP/1.1 200 OK
Host: 127.0.0.1:8080                Content-Type: text/css
                                    Content-Length: 118
(empty line = end of request)
                                    body { font-family: ...''')}
<h3>What we expect</h3>
{table(["Request", "Result"], [
    ["GET /", "200 OK, headers and the page"], ["HEAD /", "200 OK, same headers, no body"],
    ["GET /missing.html", "404 Not Found"], ["garbage", "400 Bad Request"]])}

{legend()}

<h2>Step 1: open a port and wait</h2>
<p>We create a TCP socket, attach it to an address and port, and listen. Each client that connects gets its own thread,
so a slow client does not block the others.</p>
{code(server.main)}
{bullets("<code>AF_INET, SOCK_STREAM</code>: IPv4 and TCP.",
         "<code>SO_REUSEADDR</code>: we can restart the server without waiting for the old port to be freed.",
         "<code>accept()</code> waits, then returns a <b>new</b> socket for that one client.")}

<h2>Step 2: read and check the request</h2>
<p>The first line is <code>METHOD path VERSION</code>, then <code>Name: value</code> lines, then an empty line.
We read it line by line. Anything wrong raises <code>ValueError</code>, which becomes <b>400</b>.</p>
{code(server.read_line)}
{code(server.read_request)}
{bullets("TCP delivers bytes in chunks; <code>reader.readline()</code> collects them into whole lines for us.",
         "A line over 8 KB or more than 100 headers is refused, so a client cannot fill our memory.",
         "HTTP/1.1 requires the <code>Host</code> header.")}

<h2>Step 3: find the file</h2>
<p>The URL path is turned into a file path inside <code>www/</code>. No file means <b>404</b>.</p>
{code(server.find_file)}
{bullets("<code>unquote</code> turns <code>%20</code> back into a space.",
         "<b>Security:</b> <code>GET /../server.py</code> must not leave <code>www/</code>. "
         "<code>realpath</code> resolves the <code>..</code>, then we check the result is still inside.",
         "A folder such as <code>/</code> means <code>index.html</code>.")}

<h2>Step 4: send the reply</h2>
<p>Status line, headers, empty line, then the file.</p>
{code(server.send)}
{code(server.send_error)}
{bullets("<code>Content-Length</code> tells the browser where the reply ends. Without it we would have to close the connection.",
         "HEAD sends exactly the same headers and stops there.")}

<h2>Step 5: put it together, with keep-alive</h2>
<p>This runs in each thread and repeats steps 2 to 4 for one connection.</p>
{code(server.handle)}
{bullets("Keep-alive (details in Part 5): HTTP/1.1 stays open unless told to close; HTTP/1.0 closes unless asked to stay.",
         "After 400 we close, because we no longer know where the next request starts.",
         "A silent client is disconnected after 5 seconds.")}

<h2>Try it</h2>
{pre('''python3 server.py
curl -v http://127.0.0.1:8080/                  # 200
curl -I http://127.0.0.1:8080/                  # HEAD
curl -v http://127.0.0.1:8080/missing.html      # 404
printf 'garbage\\r\\n\\r\\n' | nc 127.0.0.1 8080   # 400''')}

<h2 style="break-before:page">Part 5: keep-alive</h2>
<p>Requirement 5: support keep-alive, and test it with <code>curl -v</code> and a web browser.</p>

<h3>What is keep-alive?</h3>
<p>HTTP runs on top of TCP, and TCP must first <b>open a connection</b> (a handshake, 1 round trip) before any request can be sent.
A web page needs many files: ours needs the HTML, 1 style sheet and 30 images.</p>
<p><b>Keep-alive (a "persistent connection") means the server does not close the TCP connection after a reply,
so the next request is sent on the same connection.</b></p>
{table(["", "Without keep-alive", "With keep-alive"], [
    ["For each file", "connect, ask, receive, close", "ask, receive"],
    ["Handshakes for our page", "one per file (about 32)", "one per connection (Chrome: 6)"],
    ["Default in", "HTTP/1.0", "HTTP/1.1"]])}
<p><b>Do not misread it:</b></p>
{bullets("It does <b>not</b> mean one connection for everything. Chrome opens up to 6 at once and reuses each of them.",
         "It does <b>not</b> send requests at the same time. On one connection they go one after another.",
         "It does <b>not</b> stay open forever. Our server closes it after 5 silent seconds.",
         "It does <b>not</b> make files smaller or the network faster. It only saves handshakes, so the gain shows when the round trip is long.",
         "It is <b>not</b> TCP keepalive, a different setting that checks whether an idle peer is still there.")}

<h3>1. What we do</h3>
<p>Let one TCP connection carry many requests. Then run the same test with keep-alive <b>on</b> and <b>off</b> and compare.</p>
{sequences()}

<h3>2. Where it changes in the code</h3>
<p><b>a) Decide</b> whether to stay open (<code>wants_keep_alive</code>):</p>
{code(server.wants_keep_alive)}
<p><b>b) The switch</b> <code>--no-keep-alive</code> turns it off for the test:</p>
{snippet('parser.add_argument("--no-keep-alive"', "keep = keep_alive and wants_keep_alive")}
<p><b>c) Loop</b>: read the next request only while <code>keep</code> is true, and give up after a silent timeout:</p>
{snippet("sock.settimeout(TIMEOUT)", "while keep and reader.peek")}
<p><b>d) Tell the client</b> what we decided, and where the reply ends:</p>
{snippet("Content-Length: {len(body)}", "Connection: {", "Keep-Alive: timeout=")}

<h3>3. Test steps</h3>
{table(["Step", "Do this"], [
    ["1. Server, on", "python3 server.py --port 8081"],
    ["2. Server, off", "python3 server.py --port 8082 --no-keep-alive   (second terminal)"],
    ["3. curl", "curl -v -o /dev/null -o /dev/null http://127.0.0.1:PORT/ http://127.0.0.1:PORT/style.css"],
    ["4. Browser (Chrome)", "F12, Network, tick Disable cache, add the Connection ID column, reload"]])}
<p>If a reply does not say <code>Server: TinyServer/1.0</code>, another program owns that port: pick another one.</p>

<h3>4. What we look at, and why it changes</h3>
{table(["Look at", "Keep-alive on", "Keep-alive off", "Why"], [
    ["Connection header", "keep-alive", "close", "the server announces its decision"],
    ["curl after reply 1", "left intact", "shutting down", "the socket stays open, or is closed"],
    ["curl request 2", "Re-using existing connection", "Trying... again", "a new TCP handshake is needed"],
    ["Browser Connection ID", "6 IDs, shared", "a new ID per file", "Chrome opens up to 6 connections per host"],
    ["Cost per extra file", "1 RTT", "2 RTT", "handshake + request"]])}

<h3>5. Result: curl, keep-alive on</h3>{excerpt("curl_get_two_requests.txt")}
<h3>Result: curl, keep-alive off</h3>{excerpt("curl_keepalive_off.txt", ("$", "<", "* Connected", "* shutting"))}

<h3>6. Result: browser</h3>
{shot("browser_keepalive_on", "Keep-alive on: the Connection ID column repeats only 6 values.")}
{shot("browser_keepalive_off", "Keep-alive off: every file has its own Connection ID.")}
<p><b>Conclusion:</b> with keep-alive Chrome needs only 6 connections; without it, one for every file. In the browser the load time was almost the same
(431 ms on, 440 ms off) because on one computer the round trip is nearly zero; with a 50 ms round trip the difference is large
(see report.pdf, section 6).</p>

<h2 style="break-before:page">Part 6: Wireshark</h2>
<p>Requirement 6: capture the traffic with Wireshark and compare the number of TCP connections with keep-alive on and off.</p>

<h3>1. What we do, and what we look for</h3>
<p>Wireshark records every packet. Each TCP connection starts with exactly one <code>[SYN]</code> packet from the client,
so <b>counting the SYN packets counts the connections</b>.</p>
{table(["Packet", "Sent by", "Meaning", "Count it?"], [
    ["[SYN]", "client", "may I open a connection?", "yes"],
    ["[SYN, ACK]", "server", "yes, go on (a reply to the same connection)", "no"],
    ["[ACK]", "client", "connection is open", "no"]])}

<h3>2. What changes, and where</h3>
<p>Only one thing differs between the two captures: the server option <code>--no-keep-alive</code>.</p>
{snippet("keep = keep_alive and wants_keep_alive", "while keep and reader.peek")}
<p>When <code>keep</code> is false the loop ends and the socket closes, so the browser must send a new SYN for the next file.</p>

<h3>3. Steps</h3>
{table(["Step", "Do this"], [
    ["1. Open a capture", "wireshark results/chrome_keepalive_on.pcap   (then the _off file)"],
    ["2. Filter", "tcp.flags.syn == 1 && tcp.flags.ack == 0   then press Enter"],
    ["3. Read the count", "'Displayed: N' at the bottom right"],
    ["4. See the requests", "filter http.request (on port 8080 it is decoded as HTTP)"],
    ["5. Read one connection", "right-click a GET, Follow, TCP Stream"]])}
<p>To record your own (run the server first, reload the page, then Ctrl+C):</p>
{pre("sudo tcpdump -i lo -w /tmp/on.pcap 'tcp port 8085'")}

<h3>4. Reading the screen (keep-alive on)</h3>
{shot("wireshark_guide", "results/chrome_keepalive_on.pcap, before the filter is applied.")}
<p>The six connections, each with its own client port:</p>
{table(["Packet No.", "1", "2", "12", "13", "14", "15"], [["Client port", 48396, 48406, 48408, 48422, 48432, 48442]])}

<h3>5. Result</h3>
{table(["Client", "Keep-alive", "TCP connections", "Packets", "Load time (ms)"],
       [[r["client"], r["keep_alive"], r["connections"], r["packets"], r["ms"]] for r in results["load"]])}
<p>These numbers come from our script <code>experiment.py</code>, which counts the SYN packets in the same capture files,
with a 50 ms round trip added.</p>
<p><b>Why:</b> with keep-alive Chrome reuses its 6 connections. Without it, each of the 33 requests (page, style sheet,
30 images, tab icon) needs its own connection: more SYN packets, more packets in total, and one extra round trip each time.</p>

<h2 style="break-before:page">Part 7: load test with ab</h2>
<p>Requirement 7: measure the load time of a page with many images, using <code>ab</code> or <code>wrk</code>.
We use <code>ab</code> (ApacheBench, already installed); <code>wrk</code> is not.</p>

<h3>1. What we do, and what we look for</h3>
<p>Send the same URL 1000 times, 10 at a time, and see how fast the server answers. Do it once without keep-alive and once
with <code>-k</code>.</p>
{table(["ab option", "Meaning"], [
    ["-n 1000", "send 1000 requests in total"], ["-c 10", "10 requests at the same time"],
    ["-k", "ask for keep-alive: reuse each connection for many requests"]])}
<p></p>
{table(["Line in the result", "Meaning", "Good is"], [
    ["Requests per second", "how many replies per second", "higher"],
    ["Time per request (mean)", "time for one request, with 10 in flight", "lower"],
    ["Failed requests", "errors", "0"],
    ["Keep-Alive requests", "requests that reused a connection", "about 1000 with -k, 0 without"]])}

<h3>2. What changes, and where</h3>
<p>Nothing new in the server. <code>ab</code> without <code>-k</code> sends HTTP/1.0, so the server closes after every reply
(<code>wants_keep_alive</code>, Part 5). With <code>-k</code> it asks to stay open and the server agrees.</p>
{snippet("return connection != ", "return connection == ")}

<h3>3. Steps</h3>
{table(["Step", "Do this (one terminal tab for each)"], [
    ["1. Server", "python3 server.py --port 8087"],
    ["2. Off", "ab -n 1000 -c 10 http://127.0.0.1:8087/"],
    ["3. On", "ab -n 1000 -c 10 -k http://127.0.0.1:8087/"],
    ["4. Again", "the same two commands with /images/img01.png at the end"]])}
<p>In the server window, without <code>-k</code> every line shows a different port (1000 connections); with <code>-k</code> only
about 10 ports repeat.</p>

<h3>4. Result on this computer (no network delay)</h3>
{table(["URL", "Keep-alive", "Requests per second", "Time per request (ms)", "Failed", "Reused"],
       [[r["path"], r["keep_alive"], r["rps"], r["ms_per_request"], r["failed"], r["kept_alive"]] for r in local["runs"]])}
{bars("Requests per second, on this computer", [(p, by[p, "on"]["rps"], by[p, "off"]["rps"]) for p in local_paths], "req/s")}
<p>Keep-alive is <b>62% faster</b> for the small page and <b>33% faster</b> for the 23 KB image (one run each: repeat it and the numbers move a little, the order stays).</p>

<h3>5. Result with a 50 ms round trip</h3>
<p>The same test with 50 ms of network delay added (<code>experiment.py</code>, 300 requests): the gain is bigger because
each avoided handshake saves a full round trip.</p>
{table(["URL", "Keep-alive", "Requests per second", "Time per request (ms)"],
       [[r["path"], r["keep_alive"], r["rps"], r["ms_per_request"]] for r in results["ab"]])}

<h3>6. Whole page</h3>
<p><code>ab</code> fetches one URL. For the page with 30 images use the browser: Chrome DevTools shows <b>Load</b> at the bottom
of the Network tab, and Part 6 measured it from the capture.</p>
{table(["Page with 30 images", "Keep-alive on", "Keep-alive off"], [
    ["Chrome, this computer (DevTools Load)", "431 ms", "440 ms"],
    ["Chrome, 50 ms round trip (capture)", f"{chrome['on']['ms']} ms", f"{chrome['off']['ms']} ms"],
    ["One connection at a time, 50 ms", f"{seq['on']['ms']} ms", f"{seq['off']['ms']} ms"]])}

<h3>7. Conclusion</h3>
{bullets("Keep-alive makes the server answer faster, because connecting and closing are skipped.",
         "The gain depends on the round trip: small on one computer, large over a real network.",
         "The gain is smaller for big files, because sending the data takes most of the time.")}
</body></html>"""

    with tempfile.TemporaryDirectory() as tmp:
        source = os.path.join(tmp, "explain.html")
        with open(source, "w") as f:
            f.write(page)
        subprocess.run(["google-chrome", "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        f"--user-data-dir={tmp}/profile", "--allow-file-access-from-files", f"--print-to-pdf={os.path.join(HERE, 'explain.pdf')}",
                        "file://" + source], check=True, capture_output=True, timeout=90)
    print("wrote explain.pdf")


if __name__ == "__main__":
    main()
