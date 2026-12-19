"""Run the doubles: `python3 -m doubles --openai-port 19201 --anthropic-port 19202 --oidc-port 19090`."""

import argparse
import signal
import sys
import threading

from .anthropic_double import AnthropicHandler
from .base import DoubleServer
from .oidc_double import OidcServer
from .openai_double import OpenAIHandler

DEFAULT_REDIRECTS = (
    "http://console.localhost:8080/auth/callback",
    "http://fixture.localhost:8080/_mw/auth/callback",
)


def arguments(argv):
    p = argparse.ArgumentParser(prog="doubles", description="Deterministic vendor doubles for conformance runs.")
    p.add_argument("--host", default="127.0.0.1", help="bind address; use 0.0.0.0 for a target in a container")
    p.add_argument("--openai-port", type=int, default=19201, help="0 picks a free port")
    p.add_argument("--anthropic-port", type=int, default=19202, help="0 picks a free port")
    p.add_argument("--oidc-port", type=int, default=19090, help="0 picks a free port")
    p.add_argument("--no-oidc", action="store_true", help="do not start the issuer; the target already has one")
    p.add_argument("--issuer", help="issuer URL in discovery and tokens; default http://127.0.0.1:<oidc-port>")
    p.add_argument("--client-id", default="middleware-local")
    p.add_argument("--client-secret", default="local-fixture-secret", help="a public test value, not a secret")
    p.add_argument("--redirect-uri", action="append", help="allowed redirect URI; repeat for more")
    p.add_argument("--subject", action="append", help="subject that may sign in; repeat for more")
    p.add_argument("--slow-seconds", type=float, default=3.0, help="delay of the slow fault before the first byte")
    return p.parse_args(argv)


def main(argv=None):
    a = arguments(argv)
    servers = []
    plan = [
        ("openai", a.openai_port, lambda at: DoubleServer(at, OpenAIHandler, slow_seconds=a.slow_seconds)),
        ("anthropic", a.anthropic_port, lambda at: DoubleServer(at, AnthropicHandler, slow_seconds=a.slow_seconds)),
    ]
    if not a.no_oidc:
        plan.append(
            (
                "oidc",
                a.oidc_port,
                lambda at: OidcServer(
                    at,
                    issuer=a.issuer,
                    client_id=a.client_id,
                    client_secret=a.client_secret,
                    redirect_uris=a.redirect_uri or DEFAULT_REDIRECTS,
                    subjects=a.subject or ("operator-1", "user-1", "user-2"),
                ),
            )
        )
    for name, port, build in plan:
        try:
            servers.append((name, build((a.host, port))))
        except OSError as e:
            print(f"doubles: cannot bind {name} on {a.host}:{port}: {e.strerror}", file=sys.stderr)
            for _, s in servers:
                s.server_close()
            return 1
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    for name, s in servers:
        s.start()
        print(f"{name} http://{a.host}:{s.port}", flush=True)
    print("ready", flush=True)
    stop.wait()
    for _, s in servers:
        s.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
