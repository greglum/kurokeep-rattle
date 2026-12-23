"""What stands between the client and a server, to hold bytes back or to cut the stream at an exact place. And servers that
only read and write bytes."""

import select
import socket
import struct
import threading
import time

from process import ensure


class Relay:
    """Passes the bytes of one connection on, both ways.

    `records` is how many whole records from the server are passed on, and `extra` how many bytes of the one after them.
    What comes later is held back until `release`. If `cut` is set, the connection to the client is closed there instead.
    `drip` is the time to wait after each single byte. With `gather`, all that the server says until `release` is passed on in
    one piece. `preamble` is a pair: what the client has to send first, in the clear, and the answer to that. Only then is there a
    connection to the server. With `narrow`, few bytes of the client fit in the connection while nobody reads.
    """

    def __init__(self, port, records=None, extra=0, cut=False, drip=None, gather=False,
                 preamble=None, narrow=False):
        self.records, self.extra, self.cut, self.drip, self.gather = records, extra, cut, drip, gather
        self.server_port, self.preamble, self.came_first = port, preamble, b""
        self.listener = socket.create_server(("127.0.0.1", 0))
        if narrow:
            self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        self.port = self.listener.getsockname()[1]
        self.open = threading.Event()
        self.reading = threading.Event()
        self.reading.set()
        self.held = threading.Event()
        self.sockets = [self.listener]
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            client, _ = self.listener.accept()
            self.sockets.append(client)
            if self.preamble and not self.answered(client, *self.preamble):
                return
            server = socket.create_connection(("127.0.0.1", self.server_port))
        except OSError:
            return
        for it in (client, server):
            it.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.sockets.append(server)
        threading.Thread(target=self.up, args=(client, server), daemon=True).start()
        self.down(server, client)

    def answered(self, client, question, answer):
        """Whether the client asked this. Nothing that comes after the question is read here."""
        while len(self.came_first) < len(question):
            more = client.recv(len(question) - len(self.came_first))
            if not more:
                return False
            self.came_first += more
        if self.came_first != question:
            client.close()
            return False
        client.sendall(answer)
        return True

    def reset(self):
        """The connection to the client is gone at once, whatever is still on its way."""
        client = self.sockets[1]
        client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        client.close()

    def up(self, client, server):
        try:
            while True:
                self.reading.wait()
                content = client.recv(65536)
                if not content:
                    server.shutdown(socket.SHUT_WR)
                    return
                server.sendall(content)
        except OSError:
            pass

    def down(self, server, client):
        waiting, left = b"", self.records
        try:
            if self.gather:
                client.sendall(self.gathered(server))
            while True:
                content = server.recv(65536)
                if not content:
                    client.shutdown(socket.SHUT_WR)
                    return
                waiting += content
                while left:
                    size = 5 + int.from_bytes(waiting[3:5], "big")
                    if len(waiting) < 5 or len(waiting) < size:
                        break
                    self.pass_on(client, waiting[:size])
                    waiting, left = waiting[size:], left - 1
                if left == 0 and len(waiting) > self.extra:
                    self.pass_on(client, waiting[:self.extra])
                    waiting = waiting[self.extra:]
                    self.held.set()
                    if self.cut:
                        client.shutdown(socket.SHUT_RDWR)
                        return
                    self.open.wait()
                    left = None
                if left is None:
                    self.pass_on(client, waiting)
                    waiting = b""
        except OSError:
            pass

    def gathered(self, server):
        content = b""
        while not self.open.is_set():
            if select.select([server], [], [], 0.02)[0]:
                content += server.recv(65536)
        # What the server sent before `release` is here already, since this is one machine.
        while select.select([server], [], [], 0.1)[0]:
            content += server.recv(65536)
        return content

    def pass_on(self, client, content):
        if self.drip is None:
            client.sendall(content)
            return
        for i in range(len(content)):
            client.sendall(content[i:i + 1])
            time.sleep(self.drip)

    def release(self):
        self.open.set()

    def stop(self):
        self.open.set()
        self.reading.set()
        for it in self.sockets:
            try:
                it.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            it.close()


class Script:
    """A server that takes one connection, reads one record, sends these bytes, and then does nothing, or closes, or
    resets. It keeps what the client sent."""

    def __init__(self, answer=b"", then="wait"):
        self.answer, self.then = answer, then
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.came = b""
        self.is_done = threading.Event()
        self.connection = None
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            self.connection, _ = self.listener.accept()
            while len(self.came) < 5 or len(self.came) < 5 + int.from_bytes(self.came[3:5], "big"):
                more = self.connection.recv(65536)
                if not more:
                    return
                self.came += more
            self.connection.sendall(self.answer)
            if self.then == "reset":
                self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            if self.then != "wait":
                self.connection.close()
                return
            while True:
                more = self.connection.recv(65536)
                if not more:
                    return
                self.came += more
        except OSError:
            pass
        finally:
            self.is_done.set()

    def after_hello(self):
        """What the client sent after its ClientHello, once it closed the connection."""
        ensure(self.is_done.wait(10), "the client didn't close the connection")
        return self.came[5 + int.from_bytes(self.came[3:5], "big"):]

    def stop(self):
        self.listener.close()
        if self.connection:
            self.connection.close()
