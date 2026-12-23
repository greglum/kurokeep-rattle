"""Runs the scenarios, and prints one line for each. Everything is made anew: keys, certificates, servers and logs. They are in
a temporary folder, which is removed in the end.

usage: main.py CLIENT [--hello] [WORD ...]      only the scenarios with one of these words in their name

`--hello` shows the ClientHello as s_server decodes it.
"""

import hashlib
import os
import re
import shutil
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

import chains
import endings
import exchanges
import refusals
import requests
import traffic
import waits
from pattern import pattern
from process import Client
from servers import KEYS, GnuTls, Key, OpenSsl, messages

# Scenarios that run side by side.
WORKERS = 4


class Bench:
    """What a scenario works with. Whatever it started is stopped after it."""

    def __init__(self, folder, program, keys):
        self.folder, self.program, self.keys = folder, program, keys
        self.started, self.count = [], 0

    def keep(self, it, stop="stop"):
        self.started.append(getattr(it, stop))
        return it

    def place(self):
        self.count += 1
        path = f"{self.folder}/{self.count}"
        os.mkdir(path)
        return path

    def openssl(self, key, *options, **how):
        return self.keep(OpenSsl(self.place(), key, *options, **how))

    def gnutls(self, key, *priority, **options):
        return self.keep(GnuTls(self.place(), key, *priority, **options))

    def client(self):
        return self.keep(Client(self.program, f"{self.place()}/client.err"))

    @staticmethod
    def digest(content):
        return hashlib.sha256(content).hexdigest()

    def pattern_digest(self, count):
        return self.digest(pattern(count))

    def stop(self):
        for stop in reversed(self.started):
            stop()


def outcome(name, run, folder, program, keys):
    bench = Bench(folder, program, keys)
    start = time.monotonic()
    try:
        run(bench)
        return f"PASS {name} {time.monotonic() - start:.2f} s"
    except Exception as why:  # Whatever it is, the scenario failed, and the others go on.
        return f"FAIL {name}: {type(why).__name__}: {why}"
    finally:
        bench.stop()
        shutil.rmtree(folder, ignore_errors=True)


def show_hello(bench):
    """Not a check. The names are those that OpenSSL has for the numbers."""
    key = bench.keys["p256"]
    server = bench.openssl(key, "-groups", "P-256")
    client = bench.client()
    client.open(server.port, key, protocols="http/1.1,postgresql")
    client.finish()
    for number, record in enumerate(messages(server.end(), "ClientHello", False), 1):
        print(f"---- ClientHello {number}, as s_server decodes it")
        print(re.sub(r"\n\n+", "\n", record.text).strip("\n"))
    print("---- the rest of what s_server says")
    print(server.output().decode(errors="replace"))


def main():
    program, words = sys.argv[1], sys.argv[2:]
    scenarios = [it for part in (exchanges, requests, chains, traffic, endings, refusals, waits) for it in part.SCENARIOS]
    folder = tempfile.mkdtemp(prefix="tlslive-")
    failed = 0
    try:
        keys = {kind: Key(folder, kind, "other.example" if kind == "other" else "server.example") for kind in KEYS}
        if "--hello" in words:
            words.remove("--hello")
            bench = Bench(tempfile.mkdtemp(dir=folder), program, keys)
            try:
                show_hello(bench)
            finally:
                bench.stop()
        chosen = [it for it in scenarios if not words or any(word in it[0] for word in words)]
        with ThreadPoolExecutor(WORKERS) as pool:
            jobs = [pool.submit(outcome, name, run, tempfile.mkdtemp(dir=folder), program, keys) for name, run in chosen]
            for job in jobs:
                line = job.result()
                failed += not line.startswith("PASS ")
                print(line, flush=True)
        print(f"DONE {len(chosen)} scenarios, {failed} failed")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    sys.exit(1 if failed or not chosen else 0)


if __name__ == "__main__":
    main()
