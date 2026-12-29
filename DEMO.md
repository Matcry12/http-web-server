# Demo guide (follows the slides)

Slides: [docs/HTTP_Project_Presentation.pdf](docs/HTTP_Project_Presentation.pdf) · Report: [docs/HTTP_Project_Report.pdf](docs/HTTP_Project_Report.pdf)

## Setup (Linux Mint / Ubuntu)

```bash
sudo apt update && sudo apt install -y git python3 curl apache2-utils wireshark
git clone https://github.com/Matcry12/http-web-server && cd http-web-server
python3 -m unittest discover -s tests     # expect: 10 tests, OK
```

Use ports 8081/8082 if 8080 is busy (`ss -ltn | grep 808`).

## Live demo (slide 10): one connection or many?

Terminal A = server, terminal B = client.

| Step | Terminal A | Terminal B | Expect |
|---|---|---|---|
| 1. Keep-alive on | `python3 server.py --port 8081` | `curl -v http://127.0.0.1:8081/ http://127.0.0.1:8081/style.css 2>&1 \| grep -E "Connected\|Re-using\|Connection:"` | "Re-using existing connection", one "Connected" |
| 2. Keep-alive off | `python3 server.py --port 8082 --no-keep-alive` | same curl on port 8082 | `Connection: close`, two "Connected" |
| 3. Errors | (server from step 1) | `curl -i http://127.0.0.1:8081/nope` then `curl -i -X DELETE http://127.0.0.1:8081/` | 404 connection stays open; 400 `Connection: close` |
| 4. ApacheBench | (server from step 1) | `ab -n 300 -c 10 http://127.0.0.1:8081/` then the same with `-k` | more requests/s with `-k` |

Loopback has no delay, so the live demo shows connection reuse, not the 50 ms results.
The 50 ms numbers (slides 12-13) come from the recorded run in `results/results.json`.

## Wireshark evidence (slide 11)

```bash
wireshark results/chrome_keepalive_on.pcap
```

Display filter `tcp.flags.syn == 1 && tcp.flags.ack == 0` (one line per new connection):

| Capture | Connections (SYN) | Packets |
|---|---|---|
| `chrome_keepalive_on.pcap` | 6 | 120 |
| `chrome_keepalive_off.pcap` | 33 | 331 |

All six captures: `results/*.pcap` (sequential, 6-parallel, Chrome; keep-alive on/off).

## Reproduce the 50 ms measurements (Linux, needs tc, dumpcap, ab, google-chrome)

```bash
unshare -Urn python3 experiment.py
```
