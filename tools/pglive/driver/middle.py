"""Everybody who can be between the client and a server with TLS. Each has a port of its own, for as long as this runs.

usage: middle.py FOLDER HOST PORT

FOLDER has the certificates. The file `ports` in it gets a line `NAME PORT` for each one, when all of them listen.
"""

import os
import select
import socket
import ssl
import struct
import sys
import threading
import time

SSL_REQUEST = struct.pack(">II", 8, 80877103)
# An ErrorResponse, which nobody signed.
CLEAR_ERROR = b"SFATAL\0VFATAL\0C08P01\0Mnot from the server\0\0"
CLEAR_ERROR = b"E" + struct.pack(">I", len(CLEAR_ERROR) + 4) + CLEAR_ERROR
PLUS_AND_PLAIN = b"SCRAM-SHA-256-PLUS\0SCRAM-SHA-256\0\0"
PLAIN = b"SCRAM-SHA-256\0\0"
LONG = 60


def exactly(stream, size):
    out = b""
    while len(out) < size:
        more = stream.recv(size - len(out))
        if not more:
            raise ConnectionError("the stream ended")
        out += more
    return out


def splice(client, server, change=lambda data: data):
    """Passes bytes both ways until one side is done. `change` may change what the server says, or take its time."""
    while True:
        # What TLS has decoded already isn't seen by select.
        ready = [it for it in (client, server) if isinstance(it, ssl.SSLSocket) and it.pending()]
        for it in ready or select.select([client, server], [], [], LONG)[0]:
            data = it.recv(65536)
            other = server if it is client else client
            if not data:
                if isinstance(other, ssl.SSLSocket):
                    other.settimeout(1)
                    other.unwrap()
                return
            other.sendall(change(data) if it is server else data)


class Middle:
    def __init__(self, folder, host, port):
        self.folder, self.upstream = folder, (host, port)
        self.ports = []

    def listen(self, name, serve):
        listener = socket.create_server(("127.0.0.1", 0))
        self.ports.append((name, listener.getsockname()[1]))
        threading.Thread(target=self.accept, args=(listener, serve), daemon=True).start()

    def accept(self, listener, serve):
        number = 0
        while True:
            client, _ = listener.accept()
            client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            number += 1
            threading.Thread(target=self.run, args=(serve, client, number), daemon=True).start()

    @staticmethod
    def run(serve, client, number):
        try:
            serve(client, number)
        except (OSError, ConnectionError, ValueError):
            # The client or the server went away, which many scenarios want.
            pass
        finally:
            client.close()

    def server(self):
        server = socket.create_connection(self.upstream, LONG)
        server.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return server

    # ---- Without a key: only the bytes of TLS, or what comes before them

    def says(self, answer, stays=True):
        """This in place of `S`, and then nothing."""

        def serve(client, _):
            exactly(client, 8)
            client.sendall(answer)
            # Until the client gives up.
            while stays and client.recv(65536):
                pass

        return serve

    def passes(self, client, _):
        with self.server() as server:
            splice(client, server)

    def with_more(self, client, _):
        """The server's `S`, with a message in the clear right after it. Then everything passes."""
        with self.server() as server:
            server.sendall(exactly(client, 8))
            client.sendall(exactly(server, 1) + CLEAR_ERROR)
            splice(client, server)

    def more_later(self, client, _):
        """The same, but the message comes when the client has begun with TLS."""
        with self.server() as server:
            server.sendall(exactly(client, 8))
            client.sendall(exactly(server, 1))
            server.sendall(client.recv(65536))
            client.sendall(CLEAR_ERROR)
            splice(client, server)

    def drips(self, client, _):
        """Every byte of the server's part of the handshake takes its time."""
        with self.server() as server:
            server.sendall(exactly(client, 8))
            client.sendall(exactly(server, 1))
            server.sendall(client.recv(65536))
            while True:
                client.sendall(exactly(server, 1))
                time.sleep(0.05)

    def only_the_first(self, client, number):
        """Later connections are accepted, and get no answer."""
        if number > 1:
            time.sleep(LONG)
        self.passes(client, number)

    def cut_in_half(self, client, _):
        """What the server says after a silence comes in two halves, with a pause of 1.2 seconds between them."""
        last = time.monotonic()

        def change(data):
            nonlocal last
            was_quiet, last = time.monotonic() - last > 0.4, time.monotonic()
            if was_quiet:
                client.sendall(data[: len(data) // 2])
                time.sleep(1.2)
                data = data[len(data) // 2:]
            return data

        with self.server() as server:
            splice(client, server, change)

    def stops_reading(self, client, _):
        """Of what the client sends, 256 KiB are read, and then nothing more."""
        taken = 0
        with self.server() as server:
            while taken < 262144:
                for it in select.select([client, server], [], [], LONG)[0]:
                    data = it.recv(65536)
                    if not data:
                        return
                    if it is client:
                        taken += len(data)
                    (server if it is client else client).sendall(data)
            time.sleep(LONG)

    # ---- With a key: a man in the middle, who reads everything

    def man(self, name, protocols=("postgresql",), changes=False):
        """Ends the client's TLS with a certificate of his own, begins another TLS with the server, and passes on what is said.
        With `changes`, he takes the mechanism with channel binding off the server's list."""
        inside = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        inside.minimum_version = ssl.TLSVersion.TLSv1_3
        inside.load_cert_chain(f"{self.folder}/{name}.crt", f"{self.folder}/{name}.key")
        if protocols:
            inside.set_alpn_protocols(list(protocols))
        outside = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        outside.check_hostname, outside.verify_mode = False, ssl.CERT_NONE
        outside.set_alpn_protocols(["postgresql"])

        def without_plus(data):
            at = data.find(PLUS_AND_PLAIN)
            if not changes or at < 0:
                return data
            # The type, the length, and the code 10 come first.
            return data[: at - 8] + struct.pack(">II", 8 + len(PLAIN), 10) + PLAIN + data[at + len(PLUS_AND_PLAIN):]

        def serve(client, _):
            # A TLS record begins with 22, and an SSLRequest with 0.
            if client.recv(1, socket.MSG_PEEK) != b"\x16":
                exactly(client, 8)
                client.sendall(b"S")
            with inside.wrap_socket(client, server_side=True) as near, self.server() as server:
                server.sendall(SSL_REQUEST)
                exactly(server, 1)
                with outside.wrap_socket(server) as far:
                    splice(near, far, without_plus)

        return serve


def main():
    folder, host, port = sys.argv[1], sys.argv[2], int(sys.argv[3])
    middle = Middle(folder, host, port)
    middle.listen("passes", middle.passes)
    middle.listen("says_no", middle.says(b"N"))
    middle.listen("says_no_with_more", middle.says(b"N" + CLEAR_ERROR))
    middle.listen("says_error", middle.says(CLEAR_ERROR))
    middle.listen("says_garbage", middle.says(b"HTTP/1.1 400 Bad Request\r\n\r\n"))
    middle.listen("says_nothing", middle.says(b"", stays=False))
    middle.listen("is_silent", middle.says(b""))
    middle.listen("is_silent_after_s", middle.says(b"S"))
    middle.listen("with_more", middle.with_more)
    middle.listen("more_later", middle.more_later)
    middle.listen("drips", middle.drips)
    middle.listen("only_the_first", middle.only_the_first)
    middle.listen("cut_in_half", middle.cut_in_half)
    middle.listen("stops_reading", middle.stops_reading)
    middle.listen("man", middle.man("middle"))
    middle.listen("man_who_takes_plus_off", middle.man("middle", changes=True))
    middle.listen("man_with_ed25519", middle.man("middle_ed25519"))
    middle.listen("man_without_a_protocol", middle.man("middle", protocols=()))
    with open(f"{folder}/ports.new", "w") as out:
        out.writelines(f"{name} {port}\n" for name, port in middle.ports)
    os.rename(f"{folder}/ports.new", f"{folder}/ports")
    while True:
        time.sleep(LONG)


main()
