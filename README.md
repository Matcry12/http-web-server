# HTTP web server from TCP sockets

Static-file server in plain Python: GET/HEAD, 200/400/404, keep-alive. **Demo: [DEMO.md](DEMO.md). Final report and slides: [docs/](docs/). Read [explain.pdf](explain.pdf) first (code and steps), then [report.pdf](report.pdf) (results).**

```bash
python3 server.py                       # http://127.0.0.1:8080  (--no-keep-alive to disable)
python3 -m unittest discover -s tests   # 10 tests
curl -v http://127.0.0.1:8080/
unshare -Urn python3 experiment.py      # measurements + captures (Linux: tc, dumpcap, ab, google-chrome)
python3 make_report.py                  # rebuild report.pdf
```

| Path | What |
|---|---|
| `server.py` | the web server |
| `make_site.py`, `www/` | test page with 30 images |
| `tests/` | black-box tests |
| `experiment.py`, `results/` | measurements, curl logs, `.pcap` files for Wireshark |
| `make_report.py`, `report.pdf` | full report: results and diagrams |
| `make_explain.py`, `explain.pdf` | step-by-step explanation of the code and of tasks 4 to 7 |
| `DEMO.md` | demo script and setup, follows the slides |
| `docs/` | final report and presentation (PDF + editable) |
