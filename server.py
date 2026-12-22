#!/usr/bin/env python3
"""A small web server on plain TCP sockets."""
import argparse
import mimetypes
import os
import socket
import threading
from email.utils import formatdate
from urllib.parse import unquote

WWW = os.path.join(os.path.dirname(os.path.realpath(__file__)), "www")
TIMEOUT = 5          # seconds an idle connection stays open
MAX_LINE = 8192      # longest request line or header line we accept
STATUS = {200: "200 OK", 400: "400 Bad Request", 404: "404 Not Found"}


def read_line(reader):
    # Take one line from the connection, at most MAX_LINE bytes.
    line = reader.readline(MAX_LINE)
    # A complete line ends with a newline. No newline: too long, or cut off.
    if not line.endswith(b"\n"):
        raise ValueError("line too long or cut off")
    # Turn bytes into text and remove the "\r\n" at the end.
    return line.decode("latin-1").strip()


def read_request(reader):
    """Read and check one request. A bad request raises ValueError."""
    # First line, for example "GET /a.png HTTP/1.1".
    # split() cuts it at the spaces. Not exactly 3 words: ValueError.
    method, target, version = read_line(reader).split()

    headers = {}
    # Read header lines until the empty one. ":=" means: store the line
    # in `line` and test it in the same step (empty text counts as False).
    while line := read_line(reader):
        # Cut "Host: localhost" at the first ":" only.
        name, value = line.split(":", 1)
        # Header names ignore upper/lower case, so store them as "host".
        headers[name.lower()] = value.strip()
        if len(headers) > 100:
            raise ValueError("too many headers")

    if method not in ("GET", "HEAD"):
        raise ValueError("unsupported method")
    if version not in ("HTTP/1.0", "HTTP/1.1"):
        raise ValueError("unsupported version")
    if version == "HTTP/1.1" and "host" not in headers:
        raise ValueError("missing Host header")

    # Content-Length says how many bytes follow the headers (usually 0).
    body_size = int(headers.get("content-length", 0))
    if not 0 <= body_size <= MAX_LINE:
        raise ValueError("bad Content-Length")
    # Read and throw away those bytes, so they are not mistaken
    # for the next request.
    reader.read(body_size)

    return method, target, version, headers


def find_file(target):
    """Turn a URL path into a file inside www/. Returns None if there is none."""
    # Drop the "?..." part and decode "%20" back into a space.
    path = unquote(target.split("?")[0])
    # Build the real file path. realpath() removes any ".." in it.
    full = os.path.realpath(WWW + "/" + path)
    # A folder was asked for: serve its index.html.
    if os.path.isdir(full):
        full = os.path.join(full, "index.html")
    # Only accept an existing file that is still inside www/.
    if full.startswith(WWW + os.sep) and os.path.isfile(full):
        return full
    return None


def send(sock, status, body, content_type, keep, head_only=False):
    # Build the header text. Each line ends with "\r\n".
    # f"...{x}..." puts the value of x into the text.
    header = (f"HTTP/1.1 {STATUS[status]}\r\n"
              f"Date: {formatdate(usegmt=True)}\r\n"
              f"Server: TinyServer/1.0\r\n"
              f"Content-Type: {content_type}\r\n"
              f"Content-Length: {len(body)}\r\n"
              f"Connection: {'keep-alive' if keep else 'close'}\r\n")
    if keep:
        header += f"Keep-Alive: timeout={TIMEOUT}\r\n"
    # An empty line marks the end of the headers.
    header += "\r\n"
    # Send headers, then the file. HEAD sends the headers only.
    sock.sendall(header.encode() + (b"" if head_only else body))


def send_error(sock, status, keep, head_only=False):
    send(sock, status, f"<h1>{STATUS[status]}</h1>".encode(), "text/html", keep, head_only)


def wants_keep_alive(version, headers):
    """HTTP/1.1 stays open unless told to close. HTTP/1.0 is the opposite."""
    # The client's "Connection" header, or "" if it sent none.
    connection = headers.get("connection", "").lower()
    if version == "HTTP/1.1":
        return connection != "close"
    return connection == "keep-alive"


def handle(sock, port, keep_alive):
    """Answer requests on one connection until it should close."""
    # Stop waiting if the client is silent for TIMEOUT seconds.
    sock.settimeout(TIMEOUT)
    try:
        # makefile() lets us read the connection like a file, line by line.
        # "with" closes it automatically at the end.
        with sock, sock.makefile("rb") as reader:
            keep = True
            # One loop = one request. peek() waits for data without taking it;
            # nothing there means the client closed the connection.
            while keep and reader.peek(1):
                try:
                    method, target, version, headers = read_request(reader)
                    path = find_file(target)
                except ValueError as error:
                    print(f"port {port}: 400 ({error})", flush=True)
                    send_error(sock, 400, keep=False)
                    return

                # Stay open only if the server allows it and the client wants it.
                keep = keep_alive and wants_keep_alive(version, headers)
                head_only = method == "HEAD"
                if path:
                    # Read the whole file as raw bytes ("rb").
                    with open(path, "rb") as file:
                        body = file.read()
                    # Guess the type from the file name: ".png" gives "image/png".
                    content_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
                    send(sock, 200, body, content_type, keep, head_only)
                else:
                    send_error(sock, 404, keep, head_only)
                print(f"port {port}: {method} {target!r} -> {200 if path else 404}", flush=True)
    # The client was silent too long, or disconnected: just stop.
    except (TimeoutError, ConnectionError):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--no-keep-alive", action="store_true")
    args = parser.parse_args()

    # AF_INET = IPv4, SOCK_STREAM = TCP.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        # Lets us restart the server at once on the same port.
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        # Claim the port on this computer, then wait for connections.
        server.bind(("127.0.0.1", args.port))
        server.listen()
        print(f"Serving on http://127.0.0.1:{args.port}", flush=True)
        try:
            while True:
                # Wait for a client. We get a new socket just for that client.
                sock, address = server.accept()
                # Serve it in its own thread, so we can accept the next one now.
                # address[1] is the client's port number, used in the log.
                threading.Thread(target=handle, daemon=True,
                                 args=(sock, address[1], not args.no_keep_alive)).start()
        except KeyboardInterrupt:
            print("\nBye")


if __name__ == "__main__":
    main()
