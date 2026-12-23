"""A TLS server on the system's GnuTLS library, for one connection. It is a program of its own.

usage: gnutls_server.py OPTIONS      (a JSON object: see `main`)

It prints `listening PORT`, then `handshake ok DESCRIPTION` or `handshake failed ERROR`, and then takes commands from
standard input, one on each line, and answers each with one line. GnuTLS's own log goes to standard error.
"""

import ctypes
import hashlib
import json
import socket
import sys

SERVER = 1
# The handshake is over for the server once its Finished is sent, so that it can send data before it hears more.
ENABLE_EARLY_START = 1 << 17
PEM = 1
CREDENTIALS_CERTIFICATE = 1
SHUT_BOTH = 0
SHUT_WRITE = 1
KEY_UPDATE_PEER = 1
INTERRUPTED = -52
AGAIN = -28
REHANDSHAKE = -37
FATAL_ALERT = -12
WARNING_ALERT = -16

LOG = ctypes.CFUNCTYPE(None, ctypes.c_int, ctypes.c_char_p)


class Datum(ctypes.Structure):
    _fields_ = [("data", ctypes.c_char_p), ("size", ctypes.c_uint)]


def load():
    lib = ctypes.CDLL("libgnutls.so.30")
    lib.gnutls_strerror_name.restype = ctypes.c_char_p
    lib.gnutls_alert_get_name.restype = ctypes.c_char_p
    lib.gnutls_check_version.restype = ctypes.c_char_p
    lib.gnutls_session_get_desc.restype = ctypes.c_void_p
    lib.gnutls_session_get_desc.argtypes = [ctypes.c_void_p]
    lib.gnutls_record_send.restype = ctypes.c_ssize_t
    lib.gnutls_record_send.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
    lib.gnutls_record_send2.restype = ctypes.c_ssize_t
    lib.gnutls_record_send2.argtypes = [
        ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_uint]
    lib.gnutls_record_recv.restype = ctypes.c_ssize_t
    lib.gnutls_record_recv.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
    return lib


class Server:
    def __init__(self, options):
        self.lib = lib = load()
        self.pad = options.get("pad", 0)
        self.piece = options.get("piece", 16384)
        self.log = LOG(lambda level, text: sys.stderr.write(text.decode(errors="replace")))
        lib.gnutls_global_set_log_function(self.log)
        lib.gnutls_global_set_log_level(5)
        self.credentials = ctypes.c_void_p()
        self.check(lib.gnutls_certificate_allocate_credentials(ctypes.byref(self.credentials)))
        self.check(lib.gnutls_certificate_set_x509_key_file(
            self.credentials, options["cert"].encode(), options["key"].encode(), PEM))
        session = ctypes.c_void_p()
        flags = SERVER | (ENABLE_EARLY_START if options.get("early_start") else 0)
        self.check(lib.gnutls_init(ctypes.byref(session), flags))
        self.session = session
        self.check(lib.gnutls_priority_set_direct(session, options["priority"].encode(), None))
        self.check(lib.gnutls_credentials_set(session, CREDENTIALS_CERTIFICATE, self.credentials))
        if options.get("tickets"):
            self.ticket_key = Datum()
            self.check(lib.gnutls_session_ticket_key_generate(ctypes.byref(self.ticket_key)))
            self.check(lib.gnutls_session_ticket_enable_server(session, ctypes.byref(self.ticket_key)))
        names = [name.encode() for name in options.get("protocols", [])]
        if names:
            list_type = Datum * len(names)
            self.names = list_type(*[Datum(name, len(name)) for name in names])
            self.check(lib.gnutls_alpn_set_protocols(session, self.names, len(names), 0))
        if options.get("client_certificate"):
            lib.gnutls_certificate_server_set_request(session, options["client_certificate"])

    def name(self, code):
        text = (self.lib.gnutls_strerror_name(code) or b"?").decode()
        if code in (FATAL_ALERT, WARNING_ALERT):
            number = self.lib.gnutls_alert_get(self.session)
            text += f" alert {number}"
        return text

    def check(self, code):
        if code < 0:
            raise RuntimeError(self.name(code))
        return code

    def again(self, call):
        while True:
            code = call()
            if code not in (INTERRUPTED, AGAIN):
                return code

    def handshake(self, connection):
        self.connection = connection
        self.lib.gnutls_transport_set_int2(self.session, connection.fileno(), connection.fileno())
        code = self.again(lambda: self.lib.gnutls_handshake(self.session))
        if code < 0:
            why = self.name(code)
            # GnuTLS leaves it to the program to tell the client.
            self.lib.gnutls_alert_send_appropriate(self.session, code)
            return f"handshake failed {why}"
        # There is none yet after an early start.
        description = (ctypes.cast(self.lib.gnutls_session_get_desc(self.session), ctypes.c_char_p).value or b"-").decode()
        return f"handshake ok {description} protocol={self.protocol()} name={self.server_name()}"

    def protocol(self):
        chosen = Datum()
        if self.lib.gnutls_alpn_get_selected_protocol(self.session, ctypes.byref(chosen)) < 0:
            return "-"
        return ctypes.string_at(chosen.data, chosen.size).decode()

    def server_name(self):
        text, size, kind = ctypes.create_string_buffer(256), ctypes.c_size_t(256), ctypes.c_uint()
        code = self.lib.gnutls_server_name_get(
            self.session, text, ctypes.byref(size), ctypes.byref(kind), 0)
        return text.value.decode() if code >= 0 else "-"

    def receive(self, count):
        """Exactly so many bytes, or those that came before the end, and how it ended."""
        out = bytearray()
        room = ctypes.create_string_buffer(65536)
        while len(out) < count:
            size = min(65536, count - len(out))
            code = self.again(lambda: self.lib.gnutls_record_recv(self.session, room, size))
            if code == 0:
                return bytes(out), "closed"
            if code < 0:
                return bytes(out), self.name(code)
            out += room.raw[:code]
        return bytes(out), "ok"

    def send(self, content):
        for start in range(0, len(content), self.piece):
            piece = content[start:start + self.piece]
            done = 0
            while done < len(piece):
                rest = piece[done:]
                done += self.check(self.again(
                    lambda: self.lib.gnutls_record_send2(self.session, rest, len(rest), self.pad, 0)))

    def do(self, words):
        if words[0] == "receive":
            content, how = self.receive(int(words[1]))
            return f"{how} {len(content)} {hashlib.sha256(content).hexdigest()}"
        if words[0] == "send":
            self.send(bytes.fromhex(words[1]))
            return "ok"
        if words[0] == "pattern":
            from pattern import pattern
            self.send(pattern(int(words[1])))
            return "ok"
        if words[0] == "update":
            ask = KEY_UPDATE_PEER if words[1] == "ask" else 0
            self.check(self.again(lambda: self.lib.gnutls_session_key_update(self.session, ask)))
            return "ok"
        if words[0] == "updates":
            # One after the other, and after each one some bytes, if there are any.
            for _ in range(int(words[1])):
                self.check(self.again(lambda: self.lib.gnutls_session_key_update(
                    self.session, KEY_UPDATE_PEER if words[2] == "ask" else 0)))
                self.send(bytes.fromhex(words[3]) if len(words) > 3 else b"")
            return "ok"
        if words[0] == "empty":
            for _ in range(int(words[1])):
                self.check(self.again(lambda: self.lib.gnutls_record_send2(self.session, b"", 0, 1, 0)))
            return "ok"
        if words[0] == "alert":
            self.check(self.again(lambda: self.lib.gnutls_alert_send(self.session, int(words[1]), int(words[2]))))
            return "ok"
        if words[0] == "bye":
            how = SHUT_WRITE if words[1] == "write" else SHUT_BOTH
            code = self.again(lambda: self.lib.gnutls_bye(self.session, how))
            return "ok" if code >= 0 else self.name(code)
        if words[0] == "cut":
            self.connection.shutdown(socket.SHUT_RDWR)
            return "ok"
        return "unknown"


def main():
    options = json.loads(sys.argv[1])
    server = Server(options)
    listener = socket.create_server(("127.0.0.1", 0))
    print(f"listening {listener.getsockname()[1]} {server.lib.gnutls_check_version(None).decode()}", flush=True)
    connection, _ = listener.accept()
    listener.close()
    print(server.handshake(connection), flush=True)
    for line in sys.stdin:
        try:
            print(server.do(line.split()), flush=True)
        except RuntimeError as why:
            print(f"failed {why}", flush=True)


if __name__ == "__main__":
    main()
