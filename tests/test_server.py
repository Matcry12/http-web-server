"""Black-box tests: start server.py and talk to it with raw sockets."""
import os
import socket
import subprocess
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start(*extra):
    port = free_port()
    proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "server.py"), "--port", str(port), *extra],
                            stdout=subprocess.DEVNULL)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            return proc, port
        except OSError:
            time.sleep(0.05)
    proc.kill()
    raise RuntimeError("server did not start")


def stop(proc):
    proc.terminate()
    proc.wait(5)


def read_response(f, head_only=False):
    status = int(f.readline().split()[1])
    headers = {}
    while (line := f.readline()) not in (b"\r\n", b""):
        name, _, value = line.decode().partition(":")
        headers[name.lower()] = value.strip()
    body = b"" if head_only else f.read(int(headers["content-length"]))
    return status, headers, body


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc, cls.port = start()

    @classmethod
    def tearDownClass(cls):
        stop(cls.proc)

    def connect(self, port=None):
        sock = socket.create_connection(("127.0.0.1", port or self.port), 3)
        self.addCleanup(sock.close)
        f = sock.makefile("rb")
        self.addCleanup(f.close)
        return sock, f

    def get(self, request, head_only=False, port=None):
        sock, f = self.connect(port)
        sock.sendall(request)
        return read_response(f, head_only), f

    def test_get_200(self):
        (status, headers, body), _ = self.get(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers["content-type"])
        with open(os.path.join(ROOT, "www", "index.html"), "rb") as page:
            self.assertEqual(body, page.read())

    def test_head_has_no_body(self):
        (status, headers, _), f = self.get(
            b"HEAD / HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n", head_only=True)
        self.assertEqual(status, 200)
        self.assertGreater(int(headers["content-length"]), 0)
        self.assertEqual(f.read(), b"")

    def test_404(self):
        (status, _, _), _ = self.get(b"GET /nope HTTP/1.1\r\nHost: x\r\n\r\n")
        self.assertEqual(status, 404)

    def test_traversal_is_404(self):
        for path in (b"/../server.py", b"/%2e%2e/server.py", b"/images/../../server.py"):
            (status, _, _), _ = self.get(b"GET " + path + b" HTTP/1.1\r\nHost: x\r\n\r\n")
            self.assertEqual(status, 404, path)

    def test_400_cases(self):
        cases = [
            b"garbage\r\n\r\n",
            b"POST / HTTP/1.1\r\nHost: x\r\n\r\n",
            b"GET / HTTP/3.0\r\nHost: x\r\n\r\n",
            b"GET / HTTP/1.1\r\n\r\n",
            b"GET / HTTP/1.1\r\nHost: x\r\nbroken header\r\n\r\n",
            b"GET / HTTP/1.1\r\nHost: x\r\nContent-Length: abc\r\n\r\n",
            b"GET / HTTP/1.1\r\nHost: x\r\nX: " + b"a" * 9000 + b"\r\n\r\n",
        ]
        for request in cases:
            (status, headers, _), _ = self.get(request)
            self.assertEqual(status, 400, request[:40])
            self.assertEqual(headers["connection"], "close")

    def test_two_requests_one_connection(self):
        sock, f = self.connect()
        for _ in range(2):
            sock.sendall(b"GET /style.css HTTP/1.1\r\nHost: x\r\n\r\n")
            status, headers, _ = read_response(f)
            self.assertEqual((status, headers["connection"]), (200, "keep-alive"))

    def test_pipelining(self):
        sock, f = self.connect()
        sock.sendall(b"GET /style.css HTTP/1.1\r\nHost: x\r\n\r\nGET /nope HTTP/1.1\r\nHost: x\r\n\r\n")
        self.assertEqual(read_response(f)[0], 200)
        self.assertEqual(read_response(f)[0], 404)

    def test_connection_close(self):
        (_, headers, _), f = self.get(b"GET / HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
        self.assertEqual(headers["connection"], "close")
        self.assertEqual(f.read(), b"")

    def test_http10_closes_by_default(self):
        (_, headers, _), f = self.get(b"GET / HTTP/1.0\r\n\r\n")
        self.assertEqual(headers["connection"], "close")
        self.assertEqual(f.read(), b"")

    def test_no_keep_alive_flag(self):
        proc, port = start("--no-keep-alive")
        self.addCleanup(stop, proc)
        (_, headers, _), f = self.get(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n", port=port)
        self.assertEqual(headers["connection"], "close")
        self.assertEqual(f.read(), b"")


if __name__ == "__main__":
    unittest.main()
