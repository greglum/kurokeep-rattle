"""Per-key rate limits: requests per minute and tokens per minute."""

from ..base import Case, idempotency_key
from ..registry import case

KEYS = "crates/access/src/api_key_auth.rs"
META = "crates/resources/src/gateway_meta.rs"
QUOTAS = "crates/server/tests/it/usage_quotas.rs"
ADMIN_KEYS = "crates/access/src/api_keys.rs"


class Limits(Case):
    def over(self, response):
        self.openai_error(response, 429, kind="rate_limit_error", code="rate_limit_exceeded")
        self.assertGreaterEqual(int(response.header("retry-after")), 1)

    @case("LIMIT-001", "the request over the RPM limit is 429 with Retry-After and never reaches the vendor", KEYS)
    def test_001_rpm(self):
        rig = self.world.rig("limit-rpm", key={"rpm_limit": 2})
        self.status(self.chat(rig), 200)
        self.status(self.chat(rig), 200)
        self.over(self.chat(rig))
        self.dispatched(rig, 2)

    @case("LIMIT-002", "responses count down x-ratelimit-remaining-requests; the 429 shows 0 and a request id", META)
    def test_002_rpm_headers(self):
        rig = self.world.rig("limit-rpm-head", key={"rpm_limit": 2})
        seen = []
        for _ in range(3):
            r = self.chat(rig)
            self.assertEqual(r.header("x-ratelimit-limit-requests"), "2", str(r))
            seen.append((r.status, r.header("x-ratelimit-remaining-requests")))
        self.assertEqual(seen, [(200, "1"), (200, "0"), (429, "0")])
        self.request_id(r)

    @case("LIMIT-003", "RPM is per key: a second key of the same app is not affected", KEYS)
    def test_003_rpm_per_key(self):
        rig = self.world.rig("limit-rpm-two", key={"rpm_limit": 1})
        other = self.world.key(rig.app, rpm_limit=1)["token"]
        self.status(self.chat(rig), 200)
        self.over(self.chat(rig))
        self.status(self.chat(rig, key=other), 200)

    @case("LIMIT-004", "RPM covers every gateway surface with one counter, each in its own error envelope", KEYS)
    def test_004_rpm_surfaces(self):
        rig = self.world.rig("limit-rpm-all", key={"rpm_limit": 1})
        self.status(self.gateway("GET", "/v1/models", rig), 200)
        self.over(self.chat(rig))
        self.anthropic_error(self.messages(rig), 429, "rate_limit_error")

    @case("LIMIT-005", "a key without an RPM limit sends no rate limit headers", META)
    def test_005_no_headers(self):
        r = self.status(self.chat(self.world.shared("chat")), 200)
        self.assertIsNone(r.header("x-ratelimit-limit-requests"))

    @case("LIMIT-006", "a request whose estimate alone is over the TPM limit is 400 and names max_tokens", QUOTAS)
    def test_006_tpm_single(self):
        rig = self.world.rig("limit-tpm-one", key={"tpm_limit": 50})
        self.openai_error(self.chat(rig, "hi", max_tokens=60), 400, param="max_tokens")
        self.dispatched(rig, 0)

    @case("LIMIT-007", "the request that would pass the TPM limit within the minute is 429 with Retry-After", QUOTAS)
    def test_007_tpm(self):
        rig = self.world.rig("limit-tpm", key={"tpm_limit": 50})
        self.status(self.chat(rig, "hi", max_tokens=30), 200)
        self.over(self.chat(rig, "hi", max_tokens=30))
        self.dispatched(rig, 1)

    @case("LIMIT-008", "replaying an idempotency key does not use TPM allowance", QUOTAS)
    def test_008_tpm_replay(self):
        rig = self.world.rig("limit-tpm-replay", key={"tpm_limit": 50})
        key = {"idempotency-key": idempotency_key()}
        self.status(self.chat(rig, "hi", max_tokens=30, headers=key), 200)
        for _ in range(2):
            again = self.status(self.chat(rig, "hi", max_tokens=30, headers=key), 200).json
            self.assertIs(again.get("duplicate"), True)
        self.dispatched(rig, 1)

    @case("LIMIT-009", "limits below 1 are refused when a key is created", ADMIN_KEYS)
    def test_009_bad_limits(self):
        base = {"name": "bad", "app_id": self.world.shared("chat").app, "principal_id": self.world.user.principal_id}
        for field in ("rpm_limit", "tpm_limit"):
            self.admin_error(self.admin("POST", "/api-keys", {**base, field: 0}), 422, "validation_failed")
