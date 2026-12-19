"""Run settings from the environment. See README.md for what each one means."""

import os
import secrets
import urllib.parse
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    address: tuple  # (host, port) every socket to the target connects to
    mgmt: str  # public URL of the management origin
    app: str  # public URL of the application origin used by thread and release cases
    preview: str
    app_id: str  # the app bound to that origin
    operator: str  # OIDC subjects
    user: str
    other_user: str
    openai_seen_by_target: str
    anthropic_seen_by_target: str
    openai_seen_by_suite: str
    anthropic_seen_by_suite: str
    dead_url: str  # an address the target can dial where nothing listens
    body_limit: int
    input_chars: int
    run_id: str
    timeout: float


def load(env=None):
    env = os.environ if env is None else env
    get = lambda name, default: env.get(name) or default  # noqa: E731 - an empty value means unset
    keep = urllib.parse.urlsplit(get("KEEP_URL", "http://127.0.0.1:8080"))
    if keep.scheme != "http" or not keep.hostname:
        raise SystemExit("KEEP_URL must look like http://127.0.0.1:8080")
    port = keep.port or 80
    openai = get("DOUBLE_OPENAI_URL", "http://127.0.0.1:19201").rstrip("/")
    anthropic = get("DOUBLE_ANTHROPIC_URL", "http://127.0.0.1:19202").rstrip("/")
    return Config(
        address=(keep.hostname, port),
        mgmt=get("KEEP_MGMT_URL", f"http://console.localhost:{port}").rstrip("/"),
        app=get("KEEP_APP_URL", f"http://fixture.localhost:{port}").rstrip("/"),
        preview=get("KEEP_PREVIEW_URL", f"http://preview.localhost:{port}").rstrip("/"),
        app_id=get("KEEP_APP_ID", "fixture"),
        operator=get("KEEP_OPERATOR_SUBJECT", "operator-1"),
        user=get("KEEP_USER_SUBJECT", "user-1"),
        other_user=get("KEEP_OTHER_USER_SUBJECT", "user-2"),
        openai_seen_by_target=get("DOUBLE_OPENAI_TARGET_URL", openai).rstrip("/"),
        anthropic_seen_by_target=get("DOUBLE_ANTHROPIC_TARGET_URL", anthropic).rstrip("/"),
        openai_seen_by_suite=openai,
        anthropic_seen_by_suite=anthropic,
        dead_url=get("KEEP_DEAD_URL", "http://127.0.0.1:9").rstrip("/"),
        body_limit=int(get("KEEP_BODY_LIMIT", str(1 << 20))),
        input_chars=int(get("KEEP_INPUT_CHARS", "32000")),
        run_id=get("KEEP_RUN_ID", secrets.token_hex(4)),
        timeout=float(get("KEEP_TIMEOUT", "30")),
    )
