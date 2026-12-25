"""The Ollama node: the client against a local stand-in server (what really arrives is recorded), and
the image encoding. No Ollama, no model, no network beyond 127.0.0.1."""
import base64
import importlib.util
import io
import json
import os
import socket
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _pack import module  # noqa: E402

client = module("ollama_chat.client")
HAS_IMAGING = all(importlib.util.find_spec(name) is not None for name in ("torch", "numpy", "PIL"))

ANSWER = {
    "model": "m",
    "message": {"role": "assistant", "content": "  A story about two heroes.  "},
    "done": True,
    "done_reason": "stop",
    "prompt_eval_count": 120,
    "eval_count": 30,
    "total_duration": 2_500_000_000,
}


class FakeOllama:
    """A stand-in server: records every request, answers with `behaviour`."""

    def __init__(self):
        self.requests = []
        self.behaviour = ("ok", ANSWER)
        self.ps = None  # what GET /api/ps answers; None = 404
        self.paths = {}  # path -> (status, text) for any other GET / POST (/api/tags, /api/show)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(length)
                outer.requests.append({"path": self.path, "raw": raw, "headers": dict(self.headers)})
                if self.path in outer.paths:
                    answer = outer.paths[self.path]
                    if callable(answer):
                        answer = answer(json.loads(raw or b"{}"))
                    self.reply(*answer)
                    return
                kind, payload = outer.behaviour
                if kind == "ok":
                    self.reply(200, json.dumps(payload))
                elif kind == "status":
                    self.reply(payload[0], payload[1])
                elif kind == "redirect":
                    self.send_response(302)
                    self.send_header("Location", payload)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                elif kind == "sleep":
                    time.sleep(payload)
                    with_suppressed = getattr(self, "reply", None)
                    try:
                        with_suppressed(200, json.dumps(ANSWER))
                    except OSError:
                        pass
                elif kind == "close":
                    self.connection.shutdown(socket.SHUT_RDWR)

            def do_GET(self):
                if self.path in outer.paths:
                    outer.requests.append({"path": self.path, "raw": b"", "headers": dict(self.headers)})
                    self.reply(*outer.paths[self.path])
                elif self.path == "/api/ps" and outer.ps is not None:
                    self.reply(200, json.dumps(outer.ps))
                else:
                    self.reply(404, "{}")

            def reply(self, status, text):
                data = text.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def last_body(self):
        return json.loads(self.requests[-1]["raw"])


class WithServer(unittest.TestCase):
    def setUp(self):
        self.server = FakeOllama()
        self.addCleanup(self.server.close)


def tags(*names):
    """What /api/tags answers for a server that holds `names`."""
    return (200, json.dumps({"models": [{"name": name, "model": name} for name in names]}))


def free_port_url():
    """An address nothing listens on (a server that was there and went away)."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return "http://127.0.0.1:%d" % port


class TestSeveralServers(unittest.TestCase):
    """The list of servers: asked in order; the next one when a server is down, busy or without the model."""

    def setUp(self):
        self.servers = []

    def server(self, *models, **paths):
        fake = FakeOllama()
        fake.paths["/api/tags"] = tags(*models)
        fake.paths.update(paths)
        self.servers.append(fake)
        self.addCleanup(fake.close)
        return fake

    def rows(self, *urls, off=()):
        return json.dumps([{"address": url, "enabled": url not in off} for url in urls])

    def ask(self, *urls, model="m", settings="", off=()):
        return client.run("localhost", model, "hi", (), settings, "default", self.rows(*urls, off=off))

    def chats(self, fake):
        return [r for r in fake.requests if r["path"] == "/api/chat"]

    def test_the_first_server_that_has_the_model_answers_and_the_others_are_not_touched(self):
        first, second = self.server("m"), self.server("m")
        text, debug = self.ask(first.url, second.url)
        self.assertEqual(text, "A story about two heroes.")
        self.assertEqual((len(self.chats(first)), len(self.chats(second))), (1, 0))
        self.assertEqual(second.requests, [])
        self.assertIn(f"answered by {first.url}", debug)

    def test_a_server_that_does_not_answer_is_passed_over(self):
        second = self.server("m")
        text, debug = self.ask(free_port_url(), second.url)
        self.assertEqual(text, "A story about two heroes.")
        self.assertIn("skipped", debug)
        self.assertIn("not answering", debug)
        self.assertIn(f"answered by {second.url} after passing over 1", debug)

    def test_a_busy_server_is_passed_over_at_the_look_and_in_the_chat(self):
        busy_look = self.server("m", **{"/api/tags": (503, "{}")})
        busy_chat = self.server("m")
        busy_chat.behaviour = ("status", (503, json.dumps({"error": "server busy, please try again. maximum pending requests exceeded"})))
        good = self.server("m")
        text, debug = self.ask(busy_look.url, busy_chat.url, good.url)
        self.assertEqual(text, "A story about two heroes.")
        self.assertEqual(self.chats(busy_look), [])  # never asked to generate: the look already said busy
        self.assertEqual(len(self.chats(busy_chat)), 1)
        self.assertEqual(len(self.chats(good)), 1)
        self.assertIn("busy", debug)

    def test_a_server_without_the_model_is_passed_over(self):
        without, good = self.server("other:1b"), self.server("m:latest")
        text, debug = self.ask(without.url, good.url, model="m")  # `m` is `m:latest`
        self.assertEqual(text, "A story about two heroes.")
        self.assertEqual(self.chats(without), [])
        self.assertIn("does not have the model", debug)

    def test_a_404_model_not_found_from_the_chat_moves_on_too(self):
        # a proxy that does not list its models, then a server that does not have the model after all
        proxy = self.server(**{"/api/tags": (404, "{}")})
        proxy.behaviour = ("status", (404, json.dumps({"error": "model 'm' not found"})))
        good = self.server("m")
        text, _debug = self.ask(proxy.url, good.url)
        self.assertEqual(text, "A story about two heroes.")
        self.assertEqual(len(self.chats(proxy)), 1)  # a server that cannot say is simply tried

    def test_the_order_of_the_list_is_the_order_of_asking(self):
        a, b = self.server("m"), self.server("m")
        self.ask(b.url, a.url)
        self.assertEqual((len(self.chats(b)), len(self.chats(a))), (1, 0))

    def test_a_row_that_is_switched_off_is_skipped_and_so_are_doubles(self):
        a, b = self.server("m"), self.server("m")
        self.ask(a.url, b.url, a.url, off=(a.url,))
        self.assertEqual(a.requests, [])
        self.assertEqual(len(self.chats(b)), 1)

    def test_when_nobody_can_answer_every_reason_is_listed(self):
        gone = free_port_url()
        without = self.server("x")
        last = self.server("m")
        last.behaviour = ("status", (503, "{}"))
        text, debug = self.ask(gone, without.url, last.url)
        self.assertEqual(text, "")
        self.assertIn("ERROR: no server could answer", debug)
        for url in (gone, without.url, last.url):
            self.assertIn(url, debug.split("ERROR: no server could answer")[1].splitlines()[0])

    def test_a_bad_request_is_not_tried_elsewhere(self):
        first, second = self.server("m"), self.server("m")
        first.behaviour = ("status", (400, json.dumps({"error": "bad option"})))
        text, debug = self.ask(first.url, second.url)
        self.assertEqual(text, "")
        self.assertIn("bad option", debug)
        self.assertEqual(self.chats(second), [])  # the same request would fail there as well

    def test_a_slow_server_moves_on_after_the_timeout(self):
        slow, good = self.server("m"), self.server("m")
        slow.behaviour = ("sleep", 3)
        started = time.monotonic()
        text, debug = self.ask(slow.url, good.url, settings='{"timeout": 1}')
        self.assertEqual(text, "A story about two heroes.")
        self.assertLess(time.monotonic() - started, 2.9)
        self.assertIn("no answer within 1 s", debug)

    def test_one_server_costs_no_extra_request(self):
        only = self.server("m")
        client.run(only.url, "m", "hi", (), "", "default", self.rows(only.url))
        self.assertEqual([r["path"] for r in only.requests], ["/api/chat"])
        only.requests.clear()
        client.run(only.url, "m", "hi")  # no list at all: the address alone, as it always was
        self.assertEqual([r["path"] for r in only.requests], ["/api/chat"])

    def test_without_a_usable_list_the_address_is_used(self):
        only = self.server("m")
        for text in ("", "[]", self.rows(only.url, off=(only.url,))):
            only.requests.clear()
            client.run(only.url, "m", "hi", (), "", "default", text)
            self.assertEqual(len(self.chats(only)), 1, text)

    def test_parse_hosts(self):
        parse = client.parse_hosts
        self.assertEqual(parse("", "box"), ["http://box:11434"])
        self.assertEqual(parse('["a", {"address": "b:1", "enabled": false}, {"address": "http://c"}, "a"]', "z"),
                         ["http://a:11434", "http://c"])
        self.assertEqual(parse("[]", ""), ["http://localhost:11434"])
        for bad in ("{", '{"a": 1}', '["ftp://x"]'):
            with self.assertRaises(client.SettingsError):
                parse(bad, "x")
        self.assertEqual(len(parse(json.dumps([f"h{i}" for i in range(40)]), "")), client.MAX_HOSTS)

    def test_the_look_and_the_ping(self):
        have = self.server("qwen:8b", "llama3:latest")
        self.assertEqual(client.probe(have.url, "qwen:8b")[0], "ok")
        self.assertEqual(client.probe(have.url, "llama3")[0], "ok")
        self.assertEqual(client.probe(have.url, "nope")[0], "missing")
        self.assertEqual(client.probe(free_port_url(), "m")[0], "down")
        self.assertEqual(client.ping(have.url, "")["state"], "ok")  # no model asked: it is simply there
        self.assertEqual(client.ping(have.url, "nope")["state"], "missing")
        odd = self.server(**{"/api/tags": (200, "<html>")})
        self.assertEqual(client.probe(odd.url, "m")[0], "unknown")

    def test_the_node_checks_and_passes_the_list(self):
        node_module = module("ollama_chat.nodes") if HAS_IMAGING else None
        if node_module is None:
            self.skipTest("the node needs torch")
        good = self.server("m")
        node = node_module.BartEasyOllama()
        out = node.execute("localhost", "m", "hi", addresses=self.rows(free_port_url(), good.url))
        self.assertEqual(out["result"][0], "A story about two heroes.")
        validate = node_module.BartEasyOllama.VALIDATE_INPUTS
        self.assertTrue(validate(addresses=self.rows(good.url)))
        self.assertIn("valid JSON", validate(addresses="{"))
        self.assertIn("http(s)", validate(addresses='["ftp://x"]'))
        self.assertTrue(validate(addresses=None))


class TestAddress(unittest.TestCase):
    def test_a_bare_host_gets_http_and_the_ollama_port(self):
        for typed, want in (("localhost", "http://localhost:11434"), ("", "http://localhost:11434"),
                            ("  192.168.1.5 ", "http://192.168.1.5:11434"), ("myhost:11500", "http://myhost:11500")):
            self.assertEqual(client.normalize_address(typed), want, typed)

    def test_a_full_url_is_kept(self):
        self.assertEqual(client.normalize_address("http://box"), "http://box")
        self.assertEqual(client.normalize_address("https://proxy.example/ollama/"), "https://proxy.example/ollama")
        self.assertEqual(client.normalize_address("http://[::1]:11434"), "http://[::1]:11434")

    def test_unusable_addresses_are_refused(self):
        for bad in ("ftp://host", "http://u:p@host", "http://host?x=1", "http://host#f", "http://host:99x",
                    "http://host/a;b", "ho st", "http://", "x" * 3000, "host\nHeader: 1"):
            with self.assertRaises(client.SettingsError, msg=bad):
                client.normalize_address(bad)


class TestSettings(unittest.TestCase):
    def test_the_prefilled_settings_are_ollamas_defaults_with_a_context_of_8192(self):
        options, top, node = client.parse_settings(client.DEFAULT_SETTINGS)
        self.assertEqual(options["temperature"], 0.8)
        self.assertEqual(options["top_k"], 40)
        self.assertEqual(options["num_ctx"], 8192)
        self.assertEqual(options["seed"], -1)  # random: Ollama's real default (its docs say 0, which is a fixed seed)
        self.assertEqual((top, node), ({}, {}))

    def test_random_seed_detection(self):
        for options in ({}, {"seed": -1}, {"seed": -5}, {"seed": "x"}, {"seed": True}, {"seed": None}):
            self.assertTrue(client.is_random_seed(options), options)
        for options in ({"seed": 0}, {"seed": 42}, {"seed": 2**40}):
            self.assertFalse(client.is_random_seed(options), options)

    def test_keys_go_where_they_belong(self):
        options, top, node = client.parse_settings(json.dumps(
            {"num_ctx": 8192, "think": False, "keep_alive": "5m", "format": "json", "system": "s", "timeout": 30,
             "image_max_side": 512, "seed": 1}))
        self.assertEqual(options, {"num_ctx": 8192, "seed": 1})
        self.assertEqual(top, {"think": False, "keep_alive": "5m", "format": "json", "system": "s"})
        self.assertEqual(node, {"timeout": 30, "image_max_side": 512})

    def test_empty_settings_mean_none(self):
        self.assertEqual(client.parse_settings("  "), ({}, {}, {}))
        self.assertEqual(client.parse_settings(None), ({}, {}, {}))

    def test_values_are_passed_untouched(self):
        options, _, _ = client.parse_settings('{"num_ctx": 999999999, "anything": [1, "x"], "temperature": "hot"}')
        self.assertEqual(options, {"num_ctx": 999999999, "anything": [1, "x"], "temperature": "hot"})

    def test_bad_settings_are_named(self):
        for bad in ("{oops", "[1, 2]", "42", "null", "[" * 100000):
            with self.assertRaises(client.SettingsError, msg=bad[:20]):
                client.parse_settings(bad)

    def test_node_numbers_are_checked(self):
        self.assertEqual(client.node_number({}, "timeout", 900, 1), 900)
        self.assertEqual(client.node_number({"timeout": 5}, "timeout", 900, 1), 5)
        for bad in (0, -1, True, "x", None, float("nan")):
            with self.assertRaises(client.SettingsError):
                client.node_number({"timeout": bad}, "timeout", 900, 1)


class TestWhatReachesOllama(WithServer):
    def ask(self, settings="", images=(), prompt="придумай сценарий", model="qwen3-vl:2b-instruct"):
        return client.run(self.server.url, model, prompt, images, settings)

    def test_any_num_ctx_arrives_as_written(self):
        for value in (256, 2048, 4096, 6000, 6001, 8192, 16384, 32768, 65536, 131072, 1_000_000):
            self.ask(json.dumps({"num_ctx": value}))
            self.assertEqual(self.server.last_body()["options"]["num_ctx"], value, value)
        self.assertEqual(len(self.server.requests), 11)

    def test_the_prefilled_settings_send_8192(self):
        self.ask(client.DEFAULT_SETTINGS)
        self.assertEqual(self.server.last_body()["options"]["num_ctx"], 8192)

    def test_without_num_ctx_none_is_sent(self):
        self.ask('{"temperature": 0.8}')
        self.assertNotIn("num_ctx", self.server.last_body()["options"])
        self.ask("")
        self.assertNotIn("options", self.server.last_body())

    def test_the_request_shape(self):
        self.ask('{"num_ctx": 8192, "think": false}', images=["QUJD"])
        request = self.server.requests[-1]
        self.assertEqual(request["path"], "/api/chat")
        self.assertEqual(request["headers"]["Content-Type"], "application/json")
        body = json.loads(request["raw"])
        self.assertEqual(body["model"], "qwen3-vl:2b-instruct")
        self.assertIs(body["stream"], False)
        self.assertIs(body["think"], False)
        self.assertEqual(body["messages"], [{"role": "user", "content": "придумай сценарий", "images": ["QUJD"]}])

    def test_no_images_key_without_images(self):
        self.ask()
        self.assertNotIn("images", self.server.last_body()["messages"][0])

    def test_a_big_request_arrives_intact(self):
        images = [base64.b64encode(os.urandom(2_000_000)).decode() for _ in range(4)]  # ~10 MB of base64
        text, debug = self.ask('{"num_ctx": 32768}', images=images, prompt="x" * 50000)
        self.assertEqual(text, "A story about two heroes.")
        body = self.server.last_body()
        self.assertEqual(body["messages"][0]["images"], images)
        self.assertEqual(len(body["messages"][0]["content"]), 50000)
        self.assertIn("images: 4", debug)
        self.assertIn("request: 10.", debug)

    def test_non_ascii_text_survives(self):
        self.ask(prompt="персонажи: «Анна» и 猫")
        self.assertEqual(self.server.last_body()["messages"][0]["content"], "персонажи: «Анна» и 猫")


class TestAnswers(WithServer):
    def ask(self, settings="", **kwargs):
        return client.run(self.server.url, "m", "hi", (), settings, **kwargs)

    def test_text_is_the_message_content_stripped(self):
        text, debug = self.ask()
        self.assertEqual(text, "A story about two heroes.")
        self.assertIn("HTTP 200", debug)
        self.assertIn("done_reason: stop", debug)
        self.assertIn("prompt_eval_count: 120", debug)
        self.assertIn("total_duration: 2.5 s", debug)
        self.assertNotIn("ERROR", debug)

    def test_the_servers_footprint_is_shown(self):
        self.server.ps = {"models": [{"name": "m", "context_length": 8192, "size": 4 * 2**30, "size_vram": 2 * 2**30}]}
        _, debug = self.ask('{"num_ctx": 8192}')
        self.assertIn("loaded by the server: context 8192 | 4.0 GB | 50% on GPU", debug)
        self.assertNotIn("WARNING", debug)

    def test_a_huge_context_the_server_chose_itself_is_flagged(self):
        self.server.ps = {"models": [{"name": "m", "context_length": 262144, "size": 33 * 2**30, "size_vram": 20 * 2**30}]}
        _, debug = self.ask('{"temperature": 0.8}')
        self.assertIn("context 262144", debug)
        self.assertIn("WARNING: the server loaded this model with a context of 262144 (33 GB of memory)", debug)
        self.assertIn("OLLAMA_CONTEXT_LENGTH", debug)

    def test_a_huge_context_the_user_asked_for_is_not_a_warning(self):
        self.server.ps = {"models": [{"name": "m", "context_length": 262144, "size": 33 * 2**30, "size_vram": 33 * 2**30}]}
        self.assertNotIn("WARNING", self.ask('{"num_ctx": 262144}')[1])

    def test_a_server_without_api_ps_is_fine(self):
        text, debug = self.ask()  # fake answers 404
        self.assertEqual(text, "A story about two heroes.")
        self.assertNotIn("loaded by the server", debug)

    def test_another_model_in_memory_is_ignored(self):
        self.server.ps = {"models": [{"name": "other", "context_length": 262144, "size": 2**30, "size_vram": 2**30}]}
        self.assertNotIn("loaded by the server", self.ask()[1])

    def test_a_filled_context_is_reported_as_probable_truncation(self):
        self.server.behaviour = ("ok", {**ANSWER, "prompt_eval_count": 4096})
        _, debug = self.ask('{"num_ctx": 4096}')
        self.assertIn("WARNING", debug)
        self.assertIn("num_ctx", debug)

    def test_a_roomy_context_has_no_warning(self):
        self.server.behaviour = ("ok", {**ANSWER, "prompt_eval_count": 7421})
        _, debug = self.ask('{"num_ctx": 16384}')
        self.assertNotIn("WARNING", debug)

    def test_an_unset_context_says_the_server_decides(self):
        _, debug = self.ask("")
        self.assertIn("num_ctx not set", debug)

    def test_thinking_only_answers_are_explained(self):
        self.server.behaviour = ("ok", {**ANSWER, "message": {"role": "assistant", "content": "", "thinking": "hmm " * 10}})
        text, debug = self.ask()
        self.assertEqual(text, "")
        self.assertIn("thinking (", debug)
        self.assertIn("answer is empty", debug)
        self.assertIn("think", debug)

    def test_a_server_error_body_is_shown(self):
        self.server.behaviour = ("status", (404, json.dumps({"error": "model 'm' not found"})))
        text, debug = self.ask()
        self.assertEqual(text, "")
        self.assertIn("HTTP 404", debug)
        self.assertIn("model 'm' not found", debug)

    def test_an_error_inside_a_200_is_shown(self):
        self.server.behaviour = ("ok", {"error": "boom"})
        self.assertIn("ERROR: boom", self.ask()[1])

    def test_a_long_error_is_cut(self):
        self.server.behaviour = ("status", (500, "x" * 20000))
        debug = self.ask()[1]
        self.assertLess(len(debug), 6000)
        self.assertIn("more characters", debug)

    def test_not_json_is_reported(self):
        self.server.behaviour = ("status", (200, "<html>nope</html>"))
        text, debug = self.ask()
        self.assertEqual(text, "")
        self.assertIn("not JSON", debug)

    def test_a_redirect_is_not_followed(self):
        other = FakeOllama()
        self.addCleanup(other.close)
        self.server.behaviour = ("redirect", other.url + "/api/chat")
        text, debug = self.ask()
        self.assertEqual(text, "")
        self.assertEqual(other.requests, [])
        self.assertIn("HTTP 302", debug)

    def test_a_response_that_is_too_big_is_refused(self):
        with mock.patch.object(client, "MAX_RESPONSE_BYTES", 100):
            text, debug = self.ask()
        self.assertEqual(text, "")
        self.assertIn("larger than", debug)

    def test_a_dropped_connection(self):
        self.server.behaviour = ("close", None)
        text, debug = self.ask()
        self.assertEqual(text, "")
        self.assertIn("ERROR", debug)

    def test_a_timeout(self):
        self.server.behaviour = ("sleep", 2)
        started = time.monotonic()
        text, debug = self.ask('{"timeout": 1}')
        self.assertLess(time.monotonic() - started, 1.9)
        self.assertEqual(text, "")
        self.assertIn("no answer within 1", debug)

    def test_an_unreachable_server(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        text, debug = client.run(f"127.0.0.1:{port}", "m", "hi")
        self.assertEqual(text, "")
        self.assertIn("cannot reach", debug)

    def test_bad_input_never_sends_a_request(self):
        for args in (("", "", "hi"), ("", "m", "  "), ("ftp://x", "m", "hi")):
            text, debug = client.run(self.server.url if args[0] == "" else args[0], *args[1:])
            self.assertEqual(text, "")
            self.assertTrue(debug.startswith("ERROR"), debug)
        text, debug = client.run(self.server.url, "m", "hi", (), "{broken")
        self.assertTrue(debug.startswith("ERROR: settings is not valid JSON"))
        self.assertEqual(self.server.requests, [])


class TestThinkChoice(WithServer):
    def test_the_choices_map_to_ollamas_think(self):
        think = client.think_value
        self.assertEqual([think(c) for c in ("default", None, "")], [None, None, None])
        self.assertIs(think("off"), False)
        self.assertIs(think("on"), True)
        self.assertEqual([think(c) for c in ("low", "medium", "high")], ["low", "medium", "high"])
        with self.assertRaises(client.SettingsError):
            think("extreme")

    def test_the_node_choice_is_sent_and_beats_a_think_in_the_settings(self):
        for choice, want in (("off", False), ("on", True), ("high", "high")):
            client.run(self.server.url, "m", "hi", (), '{"think": "low", "num_ctx": 4096}', choice)
            body = self.server.last_body()
            self.assertEqual(body["think"], want, choice)
            self.assertEqual(body["options"], {"num_ctx": 4096})

    def test_default_leaves_the_settings_think_alone_and_sends_nothing_otherwise(self):
        client.run(self.server.url, "m", "hi", (), '{"think": false}', "default")
        self.assertIs(self.server.last_body()["think"], False)
        client.run(self.server.url, "m", "hi", (), "{}")
        self.assertNotIn("think", self.server.last_body())

    def test_a_wrong_choice_is_a_debug_error_and_sends_nothing(self):
        text, debug = client.run(self.server.url, "m", "hi", (), "{}", "extreme")
        self.assertEqual(text, "")
        self.assertIn("think must be one of", debug)
        self.assertEqual(self.server.requests, [])


TAGS = {"models": [
    {"name": "qwen3:4b", "size": 2_600_000_000, "modified_at": "2026-12-01T10:00:00Z",
     "details": {"family": "qwen3", "parameter_size": "4.0B", "quantization_level": "Q4_K_M", "format": "gguf"}},
    {"name": "llava:7b", "size": 4_700_000_000, "modified_at": "2026-11-01T10:00:00Z", "details": {"family": "llama"}},
    {"name": "broken:1b", "size": 1, "details": {}},
]}
SHOWN = {
    "qwen3:4b": {"capabilities": ["completion", "tools", "thinking"], "model_info": {"qwen3.context_length": 40960, "qwen3.block_count": 36}},
    "llava:7b": {"capabilities": ["completion", "vision"], "model_info": {}},
}


class TestModelList(WithServer):
    def serve(self, tags=TAGS, shown=SHOWN):
        self.server.paths["/api/tags"] = (200, json.dumps(tags))
        self.server.paths["/api/show"] = lambda body: (
            (200, json.dumps(shown[body["model"]])) if body["model"] in shown else (500, "{}"))

    def test_the_list_carries_what_each_model_can_do(self):
        self.serve()
        data = client.list_models(self.server.url)
        by_name = {m["name"]: m for m in data["models"]}
        self.assertEqual(list(by_name), ["qwen3:4b", "llava:7b", "broken:1b"])
        qwen = by_name["qwen3:4b"]
        self.assertEqual((qwen["family"], qwen["parameter_size"], qwen["quantization"], qwen["format"]), ("qwen3", "4.0B", "Q4_K_M", "gguf"))
        self.assertEqual(qwen["capabilities"], ["completion", "tools", "thinking"])
        self.assertEqual(qwen["context_length"], 40960)
        self.assertEqual(qwen["size"], 2_600_000_000)
        self.assertIn("vision", by_name["llava:7b"]["capabilities"])
        self.assertIsNone(by_name["llava:7b"]["context_length"])
        self.assertIsNone(by_name["broken:1b"]["capabilities"])  # /api/show failed: still listed, capabilities unknown
        self.assertEqual(data["address"], self.server.url)
        shown = [json.loads(r["raw"])["model"] for r in self.server.requests if r["path"] == "/api/show"]
        self.assertEqual(sorted(shown), ["broken:1b", "llava:7b", "qwen3:4b"])

    def test_an_older_server_without_capabilities(self):
        self.serve(shown={"qwen3:4b": {"details": {}}, "llava:7b": {}, "broken:1b": {}})
        self.assertTrue(all(m["capabilities"] is None for m in client.list_models(self.server.url)["models"]))

    def test_the_list_is_capped(self):
        many = {"models": [{"name": f"m{i}"} for i in range(client.MAX_MODELS + 25)]}
        self.serve(tags=many, shown={})
        data = client.list_models(self.server.url)
        self.assertEqual(len(data["models"]), client.MAX_MODELS)
        self.assertTrue(data["truncated"])

    def test_a_server_that_does_not_answer_like_ollama(self):
        self.server.paths["/api/tags"] = (200, "<html>hi</html>")
        with self.assertRaises(ValueError):
            client.list_models(self.server.url)
        self.server.paths["/api/tags"] = (500, json.dumps({"error": "boom"}))
        with self.assertRaises(ValueError) as caught:
            client.list_models(self.server.url)
        self.assertIn("boom", str(caught.exception))

    def test_bad_addresses_are_refused(self):
        for address in ("ftp://x", "http://user:pw@host", "http://h/?q=1"):
            with self.assertRaises(client.SettingsError):
                client.list_models(address)
        self.assertEqual(self.server.requests, [])


class TestThinkCheck(WithServer):
    def chat(self, **message):
        self.server.behaviour = ("ok", {**ANSWER, "message": {"role": "assistant", "content": "51", **message}})

    def test_a_model_that_thinks(self):
        self.chat(thinking="17 times 3 is 51")
        result = client.check_think(self.server.url, "m", "on", '{"num_ctx": 4096, "seed": 5}')
        self.assertEqual(result["verdict"], "works")
        self.assertEqual(result["thinking_chars"], len("17 times 3 is 51"))
        self.assertEqual(result["answer"], "51")
        body = self.server.last_body()
        self.assertIs(body["think"], True)
        self.assertEqual(body["options"], {"num_ctx": 4096, "seed": 5, "num_predict": 600, "temperature": 0})
        self.assertEqual(len(self.server.requests), 1)

    def test_a_level_silently_accepted_by_a_model_that_cannot_think(self):
        self.chat()
        self.server.paths["/api/show"] = (200, json.dumps({"capabilities": ["completion", "vision"]}))
        result = client.check_think(self.server.url, "m", "high")
        self.assertEqual(result["verdict"], "unsupported")
        self.assertIn("ignored it", result["message"])
        self.server.paths["/api/show"] = (200, json.dumps({"capabilities": ["completion", "thinking"]}))
        self.assertEqual(client.check_think(self.server.url, "m", "high")["verdict"], "no_thinking")  # it can, it just did not
        self.server.paths["/api/show"] = (404, "{}")  # an older server does not say: the plain verdict stays
        self.assertEqual(client.check_think(self.server.url, "m", "high")["verdict"], "no_thinking")

    def test_accepted_but_nothing_was_thought(self):
        self.chat()
        self.assertEqual(client.check_think(self.server.url, "m", "on")["verdict"], "no_thinking")
        self.assertEqual(client.check_think(self.server.url, "m", "default")["verdict"], "no_thinking")
        self.assertNotIn("think", self.server.last_body())
        self.assertIn("as asked", client.check_think(self.server.url, "m", "off")["message"])

    def test_a_model_that_thinks_whatever_you_say(self):
        self.chat(thinking="hmm")
        result = client.check_think(self.server.url, "m", "off")
        self.assertEqual(result["verdict"], "works")
        self.assertIn("always thinks", result["message"])

    def test_a_model_that_cannot_think(self):
        self.server.behaviour = ("status", (400, json.dumps({"error": '"llava:7b" does not support thinking'})))
        result = client.check_think(self.server.url, "llava:7b", "on")
        self.assertEqual(result["verdict"], "unsupported")
        self.assertIn("does not support thinking", result["message"])
        self.assertEqual(client.check_think(self.server.url, "llava:7b", "high")["verdict"], "unsupported")

    def test_a_level_the_model_does_not_know(self):
        self.server.behaviour = ("status", (400, json.dumps({"error": 'think value "high" is not supported for this model'})))
        result = client.check_think(self.server.url, "m", "high")
        self.assertEqual(result["verdict"], "rejected")
        self.assertIn("not supported for this model", result["message"])

    def test_other_errors(self):
        self.server.behaviour = ("status", (404, json.dumps({"error": "model 'x' not found"})))
        result = client.check_think(self.server.url, "x", "on")
        self.assertEqual(result["verdict"], "error")
        self.assertIn("not found", result["message"])
        with self.assertRaises(client.SettingsError):
            client.check_think(self.server.url, " ", "on")
        with self.assertRaises(client.SettingsError):
            client.check_think(self.server.url, "m", "extreme")
        with self.assertRaises(client.SettingsError):
            client.check_think(self.server.url, "m", "on", "{broken")


@unittest.skipUnless(HAS_IMAGING, "torch, numpy and Pillow are needed")
class TestNode(WithServer):
    def setUp(self):
        super().setUp()
        import torch

        self.torch = torch
        self.nodes = module("ollama_chat.nodes")

    def frames(self, *sizes):
        """A batch of constant-colour frames [n, h, w, 3] (all of the first size: a batch has one size)."""
        height, width = sizes[0]
        return self.torch.rand(len(sizes), height, width, 3)

    def test_each_frame_of_a_batch_is_one_jpeg(self):
        from PIL import Image

        encoded, labels = self.nodes.encode_images(self.frames((48, 64), (48, 64), (48, 64)))
        self.assertEqual(len(encoded), 3)
        self.assertEqual(labels, ["64x48"] * 3)
        picture = Image.open(io.BytesIO(base64.b64decode(encoded[0])))
        self.assertEqual((picture.format, picture.size, picture.mode), ("JPEG", (64, 48), "RGB"))

    def test_big_frames_are_scaled_down_and_small_ones_left_alone(self):
        encoded, labels = self.nodes.encode_images(self.torch.rand(1, 400, 1000, 3), max_side=500)
        self.assertEqual(labels, ["500x200"])
        self.assertEqual(self.nodes.encode_images(self.torch.rand(1, 40, 100, 3), max_side=500)[1], ["100x40"])

    def test_odd_shapes(self):
        self.assertEqual(self.nodes.encode_images(self.torch.rand(30, 40, 3))[1], ["40x30"])  # one frame
        self.assertEqual(self.nodes.encode_images(self.torch.rand(1, 30, 40, 1))[1], ["40x30"])  # grey
        self.assertEqual(self.nodes.encode_images(self.torch.rand(1, 30, 40, 4))[1], ["40x30"])  # alpha dropped
        weird = self.torch.full((1, 8, 8, 3), float("nan"))
        self.assertEqual(self.nodes.encode_images(weird)[1], ["8x8"])
        with self.assertRaises(ValueError):
            self.nodes.encode_images(self.torch.rand(0, 8, 8, 3))

    def test_the_node_sends_the_images_and_reports_them(self):
        node = self.nodes.BartEasyOllama()
        text, debug = node.chat(self.server.url, "m", "describe", self.frames((32, 32), (32, 32)),
                                '{"num_ctx": 8192, "image_max_side": 16}')
        self.assertEqual(text, "A story about two heroes.")
        self.assertIn("images sent: 16x16, 16x16", debug)
        body = self.server.last_body()
        self.assertEqual(len(body["messages"][0]["images"]), 2)
        self.assertEqual(body["options"]["num_ctx"], 8192)
        self.assertNotIn("image_max_side", body["options"])

    def test_without_images_the_node_still_works(self):
        text, debug = self.nodes.BartEasyOllama().chat(self.server.url, "m", "hi")
        self.assertEqual(text, "A story about two heroes.")
        self.assertNotIn("images sent", debug)

    def test_bad_image_settings_are_a_debug_error_not_a_crash(self):
        text, debug = self.nodes.BartEasyOllama().chat(self.server.url, "m", "hi", self.frames((8, 8)), '{"image_max_side": 1}')
        self.assertEqual(text, "")
        self.assertIn("ERROR", debug)
        self.assertEqual(self.server.requests, [])

    def test_validation(self):
        validate = self.nodes.BartEasyOllama.VALIDATE_INPUTS
        self.assertTrue(validate())
        self.assertTrue(validate(address="localhost", model="m", prompt="p", settings=client.DEFAULT_SETTINGS))
        self.assertIn("model is empty", validate(model="  "))
        self.assertIn("prompt is empty", validate(prompt=""))
        self.assertIn("not valid JSON", validate(settings="{"))
        self.assertIn("http(s)", validate(address="ftp://x"))
        self.assertIn("timeout", validate(settings='{"timeout": 0}'))

    def test_a_random_seed_runs_every_time_and_a_fixed_one_may_be_cached(self):
        changed = self.nodes.BartEasyOllama.IS_CHANGED
        for settings in (client.DEFAULT_SETTINGS, '{"temperature": 0.8}', "", '{"seed": -1}', "{broken", '{"seed": "x"}'):
            value = changed(settings)
            self.assertNotEqual(value, value, settings)  # nan
        fixed = changed('{"seed": 42, "num_ctx": 8192}')
        self.assertEqual(fixed, changed('{"seed": 42, "num_ctx": 8192}'))
        self.assertNotEqual(fixed, changed('{"seed": 43, "num_ctx": 8192}'))
        self.assertEqual(changed('{"seed": 0}'), changed('{"seed": 0}'))  # 0 is a fixed seed, not "none"
        self.assertNotEqual(changed(), changed())  # called without inputs (all linked): treated as random

    # ---- the answer box ---------------------------------------------------------

    def run_node(self, **kwargs):
        return self.nodes.BartEasyOllama().execute(self.server.url, "m", "hi", **kwargs)

    def test_an_empty_box_asks_ollama_and_hands_the_answer_to_the_frontend(self):
        out = self.run_node()
        self.assertEqual(out["result"][0], "A story about two heroes.")
        self.assertEqual(out["ui"], {"answer": ["A story about two heroes."]})
        self.assertEqual(len(self.server.requests), 1)
        self.assertEqual(self.run_node(answer="  \n")["ui"]["answer"], ["A story about two heroes."])  # blank = empty

    def test_a_filled_box_is_the_answer_and_ollama_is_not_called(self):
        out = self.run_node(answer="  saved text \n")
        self.assertEqual(out["result"][0], "saved text")
        self.assertIn("Ollama was not called", out["result"][1])
        self.assertNotIn("ui", out)
        self.assertEqual(self.server.requests, [])

    def test_a_failed_run_leaves_the_box_alone(self):
        self.server.behaviour = ("status", (500, json.dumps({"error": "boom"})))
        out = self.run_node()
        self.assertEqual(out["result"][0], "")
        self.assertIn("boom", out["result"][1])
        self.assertNotIn("answer", out["ui"])  # nothing for the box ...
        self.assertTrue(out["ui"]["problem"][0].startswith("ERROR") and "boom" in out["ui"]["problem"][0])  # ... but the button is told why

    def test_an_empty_answer_without_an_error_is_reported_too(self):
        self.server.behaviour = ("status", (200, json.dumps({"message": {"role": "assistant", "content": ""}, "done": True})))
        out = self.run_node()
        self.assertEqual(out["result"][0], "")
        self.assertEqual(len(out["ui"]["problem"]), 1)
        self.assertNotIn("answer", out["ui"])

    def test_validation_of_a_saved_answer(self):
        validate = self.nodes.BartEasyOllama.VALIDATE_INPUTS
        self.assertIs(validate(model="", prompt="", answer="x"), True)  # nothing is sent: the request does not matter
        self.assertIn("model is empty", validate(model=" ", answer=""))
        self.assertIn("prompt is empty", validate(prompt=" ", answer="  "))
        self.assertTrue(validate(answer=None))  # wired from another node: unknown until execution

    def test_caching_of_the_saved_answer(self):
        changed = self.nodes.BartEasyOllama.IS_CHANGED
        self.assertEqual(changed(answer="x"), changed(answer="x"))  # stable, whatever the seed
        self.assertEqual(changed(client.DEFAULT_SETTINGS, answer="x"), changed('{"seed": 5}', answer="x"))
        self.assertNotEqual(changed(answer="x"), changed(answer="y"))
        value = changed(client.DEFAULT_SETTINGS, answer="")  # empty box + random seed: a new answer every run
        self.assertNotEqual(value, value)

    def test_the_answer_is_written_into_the_workflow_that_the_files_will_carry(self):
        info = {"workflow": {"nodes": [
            {"id": 3, "type": "Other", "widgets_values": ["x"]},
            {"id": 7, "type": "BartEasyOllama", "widgets_values": ["localhost", "m", "hi", "{}", "", None]},
        ]}}
        out = self.run_node(unique_id="7", extra_pnginfo=info)
        self.assertEqual(info["workflow"]["nodes"][1]["widgets_values"][4], out["result"][0])
        self.assertEqual(info["workflow"]["nodes"][0]["widgets_values"], ["x"])  # nothing else is touched
        # a workflow saved before the answer box existed (four values) gets it appended
        old = {"workflow": {"nodes": [{"id": 7, "type": "BartEasyOllama", "widgets_values": ["localhost", "m", "hi", "{}"]}]}}
        self.nodes.put_answer_in_workflow(old, 7, "text")
        self.assertEqual(old["workflow"]["nodes"][0]["widgets_values"][4], "text")

    def test_the_workflow_is_left_alone_when_it_is_not_understood(self):
        put = self.nodes.put_answer_in_workflow
        for info in (None, {}, {"workflow": None}, {"workflow": {"nodes": "x"}}, {"workflow": {"nodes": [None, 5]}}):
            self.assertFalse(put(info, "7", "a"), info)
        sub = {"workflow": {"nodes": [{"id": 7, "type": "BartEasyOllama", "widgets_values": []}]}}
        self.assertFalse(put(sub, "5:7", "a"))  # a node inside a subgraph has a composite id
        self.assertEqual(sub["workflow"]["nodes"][0]["widgets_values"], [])
        as_dict = {"workflow": {"nodes": [{"id": 7, "type": "BartEasyOllama", "widgets_values": {"answer": ""}}]}}
        self.assertFalse(put(as_dict, "7", "a"))
        self.assertEqual(as_dict["workflow"]["nodes"][0]["widgets_values"], {"answer": ""})
        self.assertFalse(put({"workflow": {"nodes": [{"id": 7, "type": "Other", "widgets_values": []}]}}, "7", "a"))

    def test_a_saved_answer_does_not_touch_the_workflow(self):
        info = {"workflow": {"nodes": [{"id": 7, "type": "BartEasyOllama", "widgets_values": ["a", "m", "p", "{}", "mine"]}]}}
        self.run_node(answer="mine", unique_id="7", extra_pnginfo=info)
        self.assertEqual(info["workflow"]["nodes"][0]["widgets_values"][4], "mine")

    def test_the_switch_off_asks_every_time_and_the_new_answer_replaces_the_box(self):
        info = {"workflow": {"nodes": [{"id": 7, "type": "BartEasyOllama", "widgets_values": ["a", "m", "p", "{}", "old text", "default"]}]}}
        out = self.run_node(answer="old text", use_answer=False, unique_id="7", extra_pnginfo=info)
        self.assertEqual(out["result"][0], "A story about two heroes.")
        self.assertEqual(out["ui"], {"answer": ["A story about two heroes."]})  # the frontend puts it in the box
        self.assertEqual(info["workflow"]["nodes"][0]["widgets_values"][4], "A story about two heroes.")  # and the files carry it
        self.assertEqual(len(self.server.requests), 1)
        # on (or an old workflow's null): the box is used
        for value in (True, None):
            self.assertEqual(self.run_node(answer="old text", use_answer=value)["result"][0], "old text")
        self.assertEqual(len(self.server.requests), 1)

    def test_the_switch_in_validation_and_caching(self):
        validate = self.nodes.BartEasyOllama.VALIDATE_INPUTS
        self.assertIs(validate(model="", answer="x", use_answer=True), True)
        self.assertIn("model is empty", validate(model="", answer="x", use_answer=False))  # the box is ignored: the request counts
        changed = self.nodes.BartEasyOllama.IS_CHANGED
        self.assertEqual(changed(answer="x", use_answer=True), changed(answer="x", use_answer=True))
        value = changed(client.DEFAULT_SETTINGS, answer="x", use_answer=False)  # random seed: asks every run
        self.assertNotEqual(value, value)

    def test_the_think_choice_reaches_ollama_and_a_broken_one_is_harmless(self):
        self.run_node(think="medium")
        self.assertEqual(self.server.last_body()["think"], "medium")
        self.run_node(think=None)  # an old workflow saved a button's null here
        self.assertNotIn("think", self.server.last_body())
        validate = self.nodes.BartEasyOllama.VALIDATE_INPUTS
        self.assertTrue(validate(think="high"))
        self.assertIn("think must be one of", validate(think="extreme"))
        self.assertTrue(validate(think=None))

    def test_the_answer_input_comes_after_settings(self):
        optional = list(self.nodes.BartEasyOllama.INPUT_TYPES()["optional"])
        self.assertEqual(optional, ["images", "settings", "answer", "think", "use_answer", "addresses", "system"])

    def test_schema(self):
        spec = self.nodes.BartEasyOllama.INPUT_TYPES()
        self.assertEqual(list(spec["required"]), ["address", "model", "prompt"])
        self.assertEqual(spec["required"]["address"][1]["default"], "localhost")
        self.assertEqual(spec["optional"]["images"], ("IMAGE",))
        self.assertEqual(json.loads(spec["optional"]["settings"][1]["default"])["top_k"], 40)
        self.assertEqual(self.nodes.BartEasyOllama.RETURN_NAMES, ("text", "debug"))


@unittest.skipUnless(HAS_IMAGING, "torch, numpy and Pillow are needed")
class TestSimpleNode(WithServer):
    """BartEasyOllamaSimple: the short form of the node (prompt, servers, model, settings)."""

    def setUp(self):
        super().setUp()
        import torch

        self.torch = torch
        self.nodes = module("ollama_chat.nodes")
        self.simple = self.nodes.BartEasyOllamaSimple

    def test_it_has_only_what_the_short_form_needs(self):
        spec = self.simple.INPUT_TYPES()
        self.assertEqual(list(spec["required"]), ["address", "model", "prompt"])
        self.assertEqual(list(spec["optional"]), ["images", "settings", "addresses"])
        self.assertNotIn("hidden", spec)  # nothing is written into the workflow
        self.assertEqual(self.simple.RETURN_NAMES, ("text", "debug"))

    def test_it_asks_ollama_every_time_and_returns_the_text(self):
        node = self.simple()
        for _ in range(2):
            text, debug = node.execute(self.server.url, "m", "hi")
            self.assertEqual(text, "A story about two heroes.")
            self.assertIsInstance(debug, str)
        self.assertEqual(len(self.server.requests), 2)
        body = self.server.last_body()
        self.assertEqual((body["model"], body["messages"][0]["content"]), ("m", "hi"))
        self.assertNotIn("think", body)  # no think choice: a `think` of the settings does it

    def test_a_think_in_the_settings_still_works(self):
        self.simple().execute(self.server.url, "m", "hi", settings='{"think": "high"}')
        self.assertEqual(self.server.last_body()["think"], "high")

    def test_the_servers_are_tried_in_order(self):
        text, debug = self.simple().execute(
            "localhost", "m", "hi", addresses=json.dumps([{"address": free_port_url(), "enabled": True},
                                                          {"address": self.server.url, "enabled": True}]))
        self.assertEqual(text, "A story about two heroes.")
        self.assertIn("skipped", debug)

    def test_images_are_sent(self):
        self.simple().execute(self.server.url, "m", "describe", self.torch.rand(2, 32, 32, 3), '{"image_max_side": 16}')
        self.assertEqual(len(self.server.last_body()["messages"][0]["images"]), 2)

    def test_checks_and_the_random_seed_work_as_in_the_advanced_node(self):
        validate = self.simple.VALIDATE_INPUTS
        self.assertTrue(validate(address="localhost", model="m", prompt="p"))
        self.assertEqual(validate(model=""), "model is empty")
        self.assertEqual(validate(prompt="  "), "prompt is empty")
        self.assertIn("valid JSON", validate(addresses="{"))
        value = self.simple.IS_CHANGED(client.DEFAULT_SETTINGS)
        self.assertNotEqual(value, value)  # a random seed: nan, so every queue asks again
        fixed = self.simple.IS_CHANGED('{"seed": 7}')
        self.assertEqual(fixed, self.simple.IS_CHANGED('{"seed": 7}'))

    def test_it_is_a_separate_node_from_the_advanced_one(self):
        self.assertIsNot(self.simple, self.nodes.BartEasyOllama)
        self.assertIn("answer", self.nodes.BartEasyOllama.INPUT_TYPES()["optional"])
        self.assertNotIn("answer", self.simple.INPUT_TYPES()["optional"])


class TestSystemPrompt(unittest.TestCase):
    def test_it_goes_to_ollama_as_a_message_of_its_own(self):
        body = client.build_body("m", "hello", (), {}, {"system": "be brief", "keep_alive": "5m"})
        self.assertEqual(body["messages"], [{"role": "system", "content": "be brief"}, {"role": "user", "content": "hello"}])
        self.assertNotIn("system", body)
        self.assertEqual(body["keep_alive"], "5m")

    def test_an_empty_one_is_not_sent(self):
        for top in ({}, {"system": ""}, {"system": "  "}):
            self.assertEqual(len(client.build_body("m", "hello", (), {}, top)["messages"]), 1, top)

    def test_the_node_field_replaces_the_one_of_the_settings_and_an_empty_field_leaves_it(self):
        sent = []

        def fake(base, body, timeout):
            sent.append(body["messages"][0])
            return 200, json.dumps({"message": {"content": "ok"}})

        with mock.patch.object(client, "post_chat", fake):
            client.run("localhost", "m", "p", settings='{"system": "from settings"}', system="from the field")
            client.run("localhost", "m", "p", settings='{"system": "from settings"}', system="")
        self.assertEqual([m["content"] for m in sent], ["from the field", "from settings"])


if __name__ == "__main__":
    unittest.main()
