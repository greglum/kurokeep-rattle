"""OpenAI embeddings: vectors, order, encodings, usage, validation."""

import base64
import struct

from doubles import content

from ..base import Case, idempotency_key
from ..registry import case

GATEWAY = "crates/resources/src/openai_gateway/mod.rs"
EMBED = "crates/resources/src/embed.rs"


class Embeddings(Case):
    @property
    def rig(self):
        return self.world.shared("embed")

    def embed(self, rig=None, text="one two", headers=None, **fields):
        rig = rig or self.rig
        return self.gateway("POST", "/v1/embeddings", rig, {"model": rig.resource, "input": text, **fields}, headers)

    def near(self, got, want):
        self.assertEqual(len(got), len(want))
        for a, b in zip(got, want, strict=True):
            self.assertAlmostEqual(a, b, places=5)

    @case("GW-EMB-001", "one string gives one vector of the configured size with the vendor's values", GATEWAY)
    def test_001_single(self):
        v = self.status(self.embed(), 200).json
        self.assertEqual((v["object"], v["model"], len(v["data"])), ("list", self.rig.resource, 1))
        self.assertEqual((v["data"][0]["object"], v["data"][0]["index"]), ("embedding", 0))
        self.near(v["data"][0]["embedding"], content.vector("one two", 64))

    @case("GW-EMB-002", "a list gives one vector per input in input order, whatever order the vendor used", EMBED)
    def test_002_batch_order(self):
        texts = ["alpha", "beta", "gamma"]
        data = self.status(self.embed(text=texts), 200).json["data"]
        self.assertEqual([d["index"] for d in data], [0, 1, 2])
        for d, text in zip(data, texts, strict=True):
            self.near(d["embedding"], content.vector(text, 64))

    @case("GW-EMB-003", "usage reports the vendor's prompt tokens", GATEWAY)
    def test_003_usage(self):
        u = self.status(self.embed(text=["one two", "three"]), 200).json["usage"]
        self.assertEqual(u, {"prompt_tokens": 3, "total_tokens": 3})

    @case("GW-EMB-004", "encoding_format base64 packs the same vector as little-endian floats", GATEWAY)
    def test_004_base64(self):
        packed = self.status(self.embed(encoding_format="base64"), 200).json["data"][0]["embedding"]
        self.near(struct.unpack("<64f", base64.b64decode(packed, validate=True)), content.vector("one two", 64))

    @case("GW-EMB-005", "an unknown encoding_format is refused and names the parameter", GATEWAY)
    def test_005_bad_encoding(self):
        r = self.embed(encoding_format="hex")
        self.openai_error(r, 400, kind="invalid_request_error", param="encoding_format")

    @case("GW-EMB-006", "an empty list and a list over the item limit are refused and name input", GATEWAY)
    def test_006_input_bounds(self):
        self.openai_error(self.embed(text=[]), 400, kind="invalid_request_error", param="input")
        self.openai_error(self.embed(text=["x"] * 5000), 400, kind="invalid_request_error", param="input")

    @case("GW-EMB-007", "dimensions must match the configured size", "crates/resources/src/capabilities/mod.rs")
    def test_007_dimensions(self):
        self.status(self.embed(dimensions=64), 200)
        self.openai_error(self.embed(dimensions=32), 400, kind="invalid_request_error", param="dimensions")

    @case("GW-EMB-008", "a key without the model.embed scope is refused before any dispatch", GATEWAY)
    def test_008_scope(self):
        rig = self.world.rig("emb-scope", embed=64, model="embed", key={"scopes": ["model.generate"]})
        self.openai_error(self.embed(rig), 403, kind="permission_error")
        self.dispatched(rig, 0)

    @case("GW-EMB-009", "a resource that only generates cannot embed", "crates/kernel/src/authz.rs")
    def test_009_wrong_operation(self):
        chat = self.world.shared("chat")
        self.openai_error(self.embed(chat), 403, kind="permission_error")

    @case("GW-EMB-010", "a vendor error becomes 502 upstream_failed", EMBED)
    def test_010_vendor_error(self):
        rig = self.world.rig("emb-500", embed=64, model="fault-500")
        self.openai_error(self.embed(rig), 502, kind="upstream_error", code="upstream_failed")

    @case("GW-EMB-011", "a vector of the wrong size from the vendor is refused, not passed on", "crates/resources/src/model/openai.rs")
    def test_011_wrong_size_vector(self):
        rig = self.world.rig("emb-size", embed=64, model="embed-dim-8")
        self.openai_error(self.embed(rig), 502, kind="upstream_error")

    @case("GW-EMB-012", "an embedding repeated under one idempotency key reaches the vendor once", EMBED)
    def test_012_idempotent(self):
        rig = self.world.rig("emb-idem", embed=64, model="embed")
        key = {"idempotency-key": idempotency_key()}
        self.status(self.embed(rig, headers=key), 200)
        again = self.status(self.embed(rig, headers=key), 200).json
        self.assertIs(again.get("duplicate"), True)
        self.dispatched(rig, 1)
