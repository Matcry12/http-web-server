#!/usr/bin/env python3
"""Static web server built directly on TCP sockets (no http.server, no framework)."""
import argparse
import itertools
import os
import socket
import threading
from email.utils import formatdate
from urllib.parse import unquote

MAX_HEADER = 8192          # bytes allowed for request line + headers
REASONS = {200: "OK", 400: "Bad Request", 404: "Not Found"}
TYPES = {
    ".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript",
    ".txt": "text/plain; charset=utf-8", ".png": "image/png", ".jpg": "image/jpeg",
    ".gif": "image/gif", ".ico": "image/x-icon",
}


class BadRequest(Exception):
    pass


def parse_head(head):
    """Turn the bytes before the blank line into (method, target, version, headers)."""
    lines = head.decode("iso-8859-1").split("\r\n")
    parts = lines[0].split(" ")
    if len(parts) != 3:
        raise BadRequest("malformed request line")
    method, target, version = parts
    if method not in ("GET", "HEAD"):
        raise BadRequest("unsupported method")
    if version not in ("HTTP/1.0", "HTTP/1.1"):
        raise BadRequest("unsupported version")
    if not target.startswith("/"):
        raise BadRequest("target must start with /")
    headers = {}
    for line in lines[1:]:
        name, colon, value = line.partition(":")
        if not colon or not name or name != name.strip():
            raise BadRequest("bad header line")
        headers[name.lower()] = value.strip()
    if version == "HTTP/1.1" and "host" not in headers:
        raise BadRequest("HTTP/1.1 needs a Host header")
    return method, target, version, headers


def wants_keep_alive(version, headers):
    """HTTP/1.1 is persistent by default; HTTP/1.0 only if the client asks."""
    tokens = [t.strip() for t in headers.get("connection", "").lower().split(",")]
    if version == "HTTP/1.1":
        return "close" not in tokens
    return "keep-alive" in tokens


def resolve(root, target):
    """Map a URL path to a file inside root, or None."""
    path = unquote(target.split("?", 1)[0])
    if "\0" in path:
        return None
    full = os.path.realpath(os.path.join(root, path.lstrip("/")))
    if os.path.commonpath([root, full]) != root:   # blocks ../ escapes
        return None
    if os.path.isdir(full):
        full = os.path.join(full, "index.html")
    return full if os.path.isfile(full) else None


def build_response(status, body, ctype, keep, timeout, head_only=False):
    headers = [
        f"HTTP/1.1 {status} {REASONS[status]}",
        f"Date: {formatdate(usegmt=True)}",
        "Server: TinyServer/1.0",
        f"Content-Type: {ctype}",
        f"Content-Length: {len(body)}",
        f"Connection: {'keep-alive' if keep else 'close'}",
    ]
    if keep:
        headers.append(f"Keep-Alive: timeout={timeout:g}")
    data = ("\r\n".join(headers) + "\r\n\r\n").encode("iso-8859-1")
    return data if head_only else data + body   # HEAD: same headers, no body


def error_page(status):
    return f"<h1>{status} {REASONS[status]}</h1>\n".encode()


def read_request(sock, buf):
    """Read one request. Returns (head, leftover), or (None, b'') if the client left."""
    while b"\r\n\r\n" not in buf:
        if len(buf) > MAX_HEADER:
            raise BadRequest("headers too large")
        chunk = sock.recv(4096)
        if not chunk:
            return None, b""
        buf += chunk
    head, rest = buf.split(b"\r\n\r\n", 1)
    if len(head) > MAX_HEADER:
        raise BadRequest("headers too large")
    return head, rest


def skip_body(sock, rest, headers):
    """Discard a request body so it is not read as the next request."""
    raw = headers.get("content-length", "0")
    if not (raw.isascii() and raw.isdigit()) or len(raw) > 7:
        raise BadRequest("bad Content-Length")
    length = int(raw)
    while len(rest) < length:
        chunk = sock.recv(4096)
        if not chunk:
            break
        rest += chunk
    return rest[length:]


def handle(sock, peer, conn_id, args):
    """Serve every request that arrives on one TCP connection."""
    print(f"[conn {conn_id}] opened from port {peer[1]}", flush=True)
    sock.settimeout(args.timeout)
    buf, count = b"", 0
    try:
        with sock:
            while True:
                try:
                    head, buf = read_request(sock, buf)
                    if head is None:
                        break
                    method, target, version, headers = parse_head(head)
                    buf = skip_body(sock, buf, headers)
                except BadRequest as error:
                    print(f"[conn {conn_id}] 400 {error}", flush=True)
                    sock.sendall(build_response(400, error_page(400), TYPES[".html"], False, args.timeout))
                    break
                count += 1
                keep = args.keep_alive and wants_keep_alive(version, headers)
                path = resolve(args.root, target)
                if path:
                    status = 200
                    with open(path, "rb") as f:
                        body = f.read()
                    ctype = TYPES.get(os.path.splitext(path)[1].lower(), "application/octet-stream")
                else:
                    status, body, ctype = 404, error_page(404), TYPES[".html"]
                sock.sendall(build_response(status, body, ctype, keep, args.timeout, method == "HEAD"))
                print(f"[conn {conn_id}] #{count} {method} {target!r} -> {status}", flush=True)
                if not keep:
                    break
    except (TimeoutError, ConnectionError):
        pass   # idle too long, or the client went away
    finally:
        print(f"[conn {conn_id}] closed after {count} request(s)", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--root", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "www"))
    parser.add_argument("--no-keep-alive", dest="keep_alive", action="store_false")
    parser.add_argument("--timeout", type=float, default=5, help="idle seconds before closing")
    args = parser.parse_args()
    args.root = os.path.realpath(args.root)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((args.host, args.port))
        server.listen(128)
        print(f"Serving {args.root} on http://{args.host}:{args.port} "
              f"(keep-alive {'on' if args.keep_alive else 'off'})", flush=True)
        try:
            for conn_id in itertools.count(1):
                sock, peer = server.accept()
                threading.Thread(target=handle, args=(sock, peer, conn_id, args), daemon=True).start()
        except KeyboardInterrupt:
            print("\nBye")


if __name__ == "__main__":
    main()
