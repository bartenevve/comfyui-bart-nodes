"""Finding Ollama servers on the local network: which addresses are ever asked, and what counts as a server found.
No network: the question to each address is replaced by a function."""
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _pack import module  # noqa: E402

discover = module("ollama_chat.discover")


class TestWhichAddresses(unittest.TestCase):
    def test_only_private_addresses_of_the_computer_are_used(self):
        for ip in ("192.168.1.20", "10.0.0.5", "172.16.4.4", "172.31.255.1"):
            self.assertTrue(discover.usable(ip), ip)
        for ip in ("8.8.8.8", "172.32.0.1", "127.0.0.1", "169.254.3.3", "0.0.0.0", "::1", "fe80::1", "fd00::5", "banana", "", "192.168.1"):
            self.assertFalse(discover.usable(ip), ip)

    def test_a_network_is_the_slash_24_around_an_address(self):
        nets = discover.networks_of(["192.168.1.20", "192.168.1.77", "10.0.0.5", "8.8.8.8", "junk"])
        self.assertEqual([str(n) for n in nets], ["192.168.1.0/24", "10.0.0.0/24"])

    def test_too_many_networks_are_cut(self):
        nets = discover.networks_of([f"10.0.{i}.5" for i in range(10)])
        self.assertEqual(len(nets), discover.MAX_NETWORKS)

    def test_the_hosts_exclude_the_network_the_broadcast_and_this_computer(self):
        nets = discover.networks_of(["192.168.1.20"])
        hosts = discover.candidates(nets, ["192.168.1.20"])
        self.assertEqual(len(hosts), 253)
        for skipped in ("192.168.1.0", "192.168.1.255", "192.168.1.20"):
            self.assertNotIn(skipped, hosts)
        self.assertEqual(hosts[0], "192.168.1.1")

    def test_a_computer_with_no_private_network_scans_nothing(self):
        asked = []
        result = discover.scan(local_ips=["8.8.8.8", "127.0.0.1"], look=lambda ip: asked.append(ip) or ("ok", ""))
        self.assertEqual((asked, result["networks"], result["found"], result["scanned"]), ([], [], [], 0))
        self.assertTrue(result["complete"])


class TestScan(unittest.TestCase):
    def test_servers_that_answer_like_ollama_are_found_in_address_order(self):
        table = {"10.0.0.9": ("ok", "3 models"), "10.0.0.10": ("busy", "HTTP 503"), "10.0.0.2": ("missing", "1 models"),
                 "10.0.0.50": ("unknown", "HTTP 200"), "10.0.0.60": ("down", "refused")}
        result = discover.scan(local_ips=["10.0.0.7"], look=lambda ip: table.get(ip, ("down", "no answer")))
        self.assertEqual([f["address"] for f in result["found"]], ["10.0.0.2", "10.0.0.9", "10.0.0.10"])  # numeric, not text, order
        self.assertEqual(result["found"][0]["detail"], "1 models")
        self.assertEqual((result["networks"], result["scanned"], result["complete"]), (["10.0.0.0/24"], 253, True))

    def test_this_computer_is_not_asked(self):
        asked = []
        discover.scan(local_ips=["10.0.0.7"], look=lambda ip: asked.append(ip) or ("down", ""))
        self.assertNotIn("10.0.0.7", asked)
        self.assertEqual(len(set(asked)), 253)

    def test_one_broken_address_does_not_end_the_scan(self):
        def look(ip):
            if ip == "10.0.0.3":
                raise RuntimeError("odd")
            return ("ok", "1 models") if ip == "10.0.0.4" else ("down", "")

        result = discover.scan(local_ips=["10.0.0.7"], look=look)
        self.assertEqual([f["address"] for f in result["found"]], ["10.0.0.4"])

    def test_the_deadline_ends_a_slow_scan_and_says_so(self):
        def slow(ip):
            time.sleep(0.6)
            return ("ok", "")

        started = time.monotonic()
        result = discover.scan(local_ips=["10.0.0.7"], look=slow, deadline=0.3, at_once=8)
        self.assertLess(time.monotonic() - started, 1.5)
        self.assertFalse(result["complete"])
        self.assertLess(result["scanned"], 253)

    def test_the_question_is_the_model_list_on_ollamas_port_asked_quickly(self):
        seen = []

        def fake_probe(base, model, timeout):
            seen.append((base, model, timeout))
            return ("down", "")

        with mock.patch.object(discover.client, "probe", fake_probe):
            discover.scan(local_ips=["192.168.5.9"])
        self.assertEqual(len(seen), 253)
        self.assertTrue(all(base.startswith("http://192.168.5.") and base.endswith(":11434") for base, _, _ in seen))
        self.assertTrue(all(model == "" and timeout == discover.LOOK_TIMEOUT for _, model, timeout in seen))


if __name__ == "__main__":
    unittest.main()


class TestScanRoute(unittest.TestCase):
    """The route's one-at-a-time and short-memory rules, with ComfyUI's `server` module replaced and no real scan."""

    def setUp(self):
        import importlib.util
        import types

        if importlib.util.find_spec("aiohttp") is None:
            self.skipTest("aiohttp is needed")
        fake = types.ModuleType("server")
        routes = types.SimpleNamespace(post=lambda path: (lambda handler: handler))
        fake.PromptServer = types.SimpleNamespace(instance=types.SimpleNamespace(routes=routes))
        patcher = mock.patch.dict(sys.modules, {"server": fake})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.routes = module("ollama_chat.routes")
        self.routes._last_scan.update(at=0.0, result=None)

    def test_a_scan_made_a_moment_ago_is_handed_out_again(self):
        with mock.patch.object(self.routes.discover, "scan", return_value={"found": []}) as scan:
            first = self.routes._scan_once()
            second = self.routes._scan_once()
        self.assertEqual(scan.call_count, 1)
        self.assertIs(first, second)

    def test_an_old_scan_is_made_again(self):
        with mock.patch.object(self.routes.discover, "scan", return_value={"found": []}) as scan:
            self.routes._scan_once()
            self.routes._last_scan["at"] -= self.routes.SCAN_CACHE_SECONDS + 1
            self.routes._scan_once()
        self.assertEqual(scan.call_count, 2)

    def test_while_one_scan_runs_another_is_refused(self):
        self.routes._scan_lock.acquire()
        try:
            with mock.patch.object(self.routes.discover, "scan") as scan:
                self.assertIsNone(self.routes._scan_once())
            scan.assert_not_called()
        finally:
            self.routes._scan_lock.release()
        with mock.patch.object(self.routes.discover, "scan", return_value={"found": []}):
            self.assertIsNotNone(self.routes._scan_once())  # and the lock is free again
