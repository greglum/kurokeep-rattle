"""Threads: stored conversations on the app origin, private to one person, redacted at rest."""

from ..base import Case, idempotency_key
from ..registry import case

THREADS = "crates/resources/src/threads/mod.rs"
TURN = "crates/resources/src/threads/turn.rs"
STORE = "crates/resources/src/threads/store.rs"
E2E = "crates/server/tests/it/conversation_threads/mod.rs"
LIFECYCLE = "crates/server/tests/it/conversation_threads/lifecycle.rs"
BASE = "/_mw/api/v1/threads"


class Threads(Case):
    @property
    def me(self):
        return self.world.app_session("user")

    @property
    def model(self):
        """(resource id, vendor model) that the app and the user may call."""

        def build():
            self.world.site_app()
            made = self.world.resource("thread-model")
            self.world.allow(self.config.app_id, made[0])
            return made

        return self.world.once("thread model", build)

    def thread(self, title="Conformance", person=None, **fields):
        """A new thread, deleted after the case: the target caps them per person and app."""
        person = person or self.me
        made = self.status(person.call("POST", BASE, {"title": title, **fields}), 201).json
        self.addCleanup(self.erase, person, made["id"])
        return made

    def erase(self, person, thread_id):
        self.status(person.call("DELETE", f"{BASE}/{thread_id}"), 200, 404)

    def read(self, thread_id):
        return self.status(self.me.call("GET", f"{BASE}/{thread_id}"), 200).json

    def turn(self, thread_id, content, key=None, **fields):
        body = {"resource": self.model[0], "content": content, "max_tokens": 50, **fields}
        headers = {"idempotency-key": key or idempotency_key(), "accept": "text/event-stream"}
        return self.me.call("POST", f"{BASE}/{thread_id}/turns", body, headers)

    def done(self, response):
        self.status(response, 200)
        last = response.events[-1]
        self.assertEqual(last.name, "done", str(response))
        return last.json

    @case("THREAD-001", "a new thread reads back, is listed, and has no messages", LIFECYCLE)
    def test_001_create(self):
        made = self.thread("First thread", system_prompt="Be brief.")
        back = self.read(made["id"])
        self.assertEqual((back["title"], back["system_prompt"], back["messages"]), ("First thread", "Be brief.", []))
        listed = self.status(self.me.call("GET", f"{BASE}?limit=200"), 200).json["items"]
        self.assertIn(made["id"], [t["id"] for t in listed])

    @case("THREAD-002", "a turn streams start, deltas and done, and stores both messages in order", E2E)
    def test_002_turn(self):
        tid = self.thread()["id"]
        r = self.turn(tid, "hello there")
        done = self.done(r)
        names = [e.name for e in r.events]
        self.assertEqual(names[0], "start")
        self.assertEqual("".join(e.json["text"] for e in r.events if e.name == "delta"), "Echo: hello there")
        self.assertEqual((done["thread_id"], done["persisted"]), (tid, True))
        got = self.read(tid)["messages"]
        self.assertEqual([(m["role"], m["content"]) for m in got], [("user", "hello there"), ("assistant", "Echo: hello there")])
        self.assertEqual([m["id"] for m in got], [done["user_message_id"], done["assistant_message_id"]])
        self.assertEqual(got[1]["parent_id"], got[0]["id"])

    @case("THREAD-003", "the next turn sends the system prompt and the earlier messages to the vendor", E2E)
    def test_003_history(self):
        tid = self.thread(system_prompt="Be brief.")["id"]
        first = self.done(self.turn(tid, "first turn"))
        self.done(self.turn(tid, "second turn", parent_id=first["assistant_message_id"]))
        sent = self.world.dispatches(self.model[1])[-1]["body"]["messages"]
        self.assertEqual(
            [(m["role"], m["content"]) for m in sent],
            [("system", "Be brief."), ("user", "first turn"), ("assistant", "Echo: first turn"), ("user", "second turn")],
        )

    @case("THREAD-004", "titles, system prompts and messages are redacted at rest without any policy", STORE)
    def test_004_redaction(self):
        tid = self.thread("SSN 123-45-6789", system_prompt="mail person@example.test")["id"]
        self.done(self.turn(tid, "number 123-45-6789"))
        back = self.status(self.me.call("GET", f"{BASE}/{tid}"), 200)
        self.assertNotIn("123-45-6789", back.text)
        self.assertNotIn("person@example.test", back.text)
        self.assertIn("[REDACTED:SSN]", back.json["title"])
        self.assertIn("[REDACTED:EMAIL]", back.json["system_prompt"])

    @case("THREAD-005", "another person on the same app cannot list, read, write or delete the thread", LIFECYCLE)
    def test_005_private(self):
        tid = self.thread("Private")["id"]
        other = self.world.app_session("other_user")
        listed = self.status(other.call("GET", f"{BASE}?limit=200"), 200).json["items"]
        self.assertNotIn(tid, [t["id"] for t in listed])
        self.admin_error(other.call("GET", f"{BASE}/{tid}"), 404, "not_found")
        self.admin_error(other.call("PATCH", f"{BASE}/{tid}", {"title": "Mine now"}), 404, "not_found")
        self.admin_error(other.call("DELETE", f"{BASE}/{tid}"), 404, "not_found")
        self.assertEqual(self.read(tid)["title"], "Private")

    @case("THREAD-006", "a turn needs an idempotency key and text", TURN)
    def test_006_turn_rules(self):
        tid = self.thread()["id"]
        body = {"resource": self.model[0], "content": "hi", "max_tokens": 20}
        self.admin_error(self.me.call("POST", f"{BASE}/{tid}/turns", body), 422, "validation_failed")
        self.admin_error(self.turn(tid, ""), 422, "validation_failed", "/content")
        self.assertEqual(self.read(tid)["messages"], [])

    @case("THREAD-007", "replaying a turn's idempotency key adds no message and no vendor call", E2E)
    def test_007_replay(self):
        tid, key = self.thread()["id"], idempotency_key()
        self.done(self.turn(tid, "once only", key))
        before = len(self.world.dispatches(self.model[1]))
        again = self.status(self.turn(tid, "once only", key), 200).json
        self.assertEqual((again["duplicate"], again["billing_state"]), (True, "settled"))
        self.assertEqual(len(self.read(tid)["messages"]), 2)
        self.assertEqual(len(self.world.dispatches(self.model[1])), before)

    @case("THREAD-008", "a thread can be renamed; an empty change is 422", THREADS)
    def test_008_rename(self):
        tid = self.thread("Before")["id"]
        self.status(self.me.call("PATCH", f"{BASE}/{tid}", {"title": "After"}), 200)
        self.assertEqual(self.read(tid)["title"], "After")
        self.admin_error(self.me.call("PATCH", f"{BASE}/{tid}", {}), 422, "validation_failed")

    @case("THREAD-009", "a deleted thread is 404 to a read and to a second delete", THREADS)
    def test_009_delete(self):
        tid = self.thread()["id"]
        self.assertEqual(self.status(self.me.call("DELETE", f"{BASE}/{tid}"), 200).json, {"deleted": True, "id": tid})
        self.admin_error(self.me.call("GET", f"{BASE}/{tid}"), 404, "not_found")
        self.admin_error(self.me.call("DELETE", f"{BASE}/{tid}"), 404, "not_found")

    @case("THREAD-010", "with conversation storage off every thread call is 403, and works again when it is on", E2E)
    def test_010_storage_off(self):
        me = self.me
        app = self.storage_off()
        self.admin_error(me.call("GET", BASE), 403, "forbidden")
        self.admin_error(me.call("POST", BASE, {"title": "No"}), 403, "forbidden")
        self.world.keep_conversations(app, True)
        self.status(me.call("GET", BASE), 200)

    @case("THREAD-011", "threads need a session, and a mutation needs the CSRF token", "crates/access/src/session.rs")
    def test_011_session(self):
        r = self.gateway("GET", BASE, origin=self.config.app)
        self.admin_error(r, 401, "unauthenticated")
        r = self.me.call("POST", BASE, {"title": "No"}, {"x-csrf-token": None})
        self.admin_error(r, 403, "csrf_failed")

    def emptied(self):
        """The second person's app session with no threads, now and after the case."""
        person = self.world.app_session("other_user")
        self.status(person.call("DELETE", BASE), 200)
        self.addCleanup(lambda: self.status(person.call("DELETE", BASE), 200))
        return person

    def storage_off(self):
        app = self.world.site_app()
        self.addCleanup(self.world.keep_conversations, app, True)
        self.world.keep_conversations(app, False)
        return app

    @case("THREAD-012", "a person can keep 100 threads in one app; the next is 409 until one is deleted", THREADS)
    def test_012_thread_cap(self):
        person = self.emptied()
        ids = [self.status(person.call("POST", BASE, {"title": f"Thread {n}"}), 201).json["id"] for n in range(100)]
        self.admin_error(person.call("POST", BASE, {"title": "One more"}), 409, "conflict")
        self.thread("Another person is not affected")
        self.status(person.call("DELETE", f"{BASE}/{ids[0]}"), 200)
        self.status(person.call("POST", BASE, {"title": "One more"}), 201)

    @case("THREAD-013", "a thread holds 200 messages; the next turn is 409 and reaches no vendor", STORE)
    def test_013_message_cap(self):
        tid = self.thread("Full")["id"]
        first = self.done(self.turn(tid, "start"))["assistant_message_id"]
        for _ in range(99):
            # Every turn answers the first one, so the history sent to the vendor stays short.
            self.assertIs(self.done(self.turn(tid, "more", parent_id=first))["persisted"], True)
        before = len(self.world.dispatches(self.model[1]))
        self.admin_error(self.turn(tid, "too many", parent_id=first), 409, "conflict")
        self.assertEqual(len(self.read(tid)["messages"]), 200)
        self.assertEqual(len(self.world.dispatches(self.model[1])), before)
        self.done(self.turn(self.thread("Room")["id"], "still fine"))

    @case("THREAD-014", "a system prompt may have 16,000 characters, or the model input limit when that is lower", THREADS)
    def test_014_system_prompt_cap(self):
        cap = min(self.config.input_chars, 16_000)
        self.assertEqual(len(self.thread(system_prompt="x" * cap)["system_prompt"]), cap)
        r = self.me.call("POST", BASE, {"title": "Long", "system_prompt": "x" * (cap + 1)})
        self.admin_error(r, 422, "validation_failed", "/system_prompt")

    @case("THREAD-015", "a turn that was running when storage was switched off is not stored, even if it is on again", STORE)
    def test_015_generation(self):
        slow, vendor = self.world.resource("thread-slow", model="fault-slow")
        self.world.allow(self.world.site_app(), slow)
        tid = self.thread("Opted out")["id"]

        def off_and_on():
            self.world.keep_conversations(self.storage_off(), True)

        r = self.in_flight(vendor, lambda: self.turn(tid, "hello there", resource=slow), off_and_on)
        self.assertIs(self.done(r)["persisted"], False)
        self.assertEqual(self.read(tid)["messages"], [])
        self.assertIs(self.done(self.turn(tid, "hello again", resource=slow))["persisted"], True)

    @case("THREAD-016", "with storage off a person can still delete one thread or all of them", THREADS)
    def test_016_erase_when_off(self):
        person = self.emptied()
        ids = [self.thread(f"Erase {n}", person)["id"] for n in range(3)]
        self.storage_off()
        self.admin_error(person.call("GET", f"{BASE}/{ids[0]}"), 403, "forbidden")
        gone = self.status(person.call("DELETE", f"{BASE}/{ids[0]}"), 200).json
        self.assertEqual(gone, {"deleted": True, "id": ids[0]})
        self.assertEqual(self.status(person.call("DELETE", BASE), 200).json, {"deleted": 2})
        self.world.keep_conversations(self.config.app_id, True)
        self.assertEqual(self.status(person.call("GET", BASE), 200).json["items"], [])
