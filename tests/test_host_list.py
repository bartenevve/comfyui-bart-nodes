"""The Easy Ollama server list's rules (order, ON / OFF, never all off, no doubles): plain functions in
js/bart_host_list_logic.js, run under `node` when it is installed. The rows themselves are checked in a real ComfyUI."""
import json
import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.abspath(__file__))
LOGIC = os.path.join(os.path.dirname(ROOT), "js", "bart_host_list_logic.js")
NODE = shutil.which("node")

CHECKS = r"""
import * as L from %s;
const R = (...items) => items.map((i) => (typeof i === "string" ? { address: i, enabled: true } : { address: i[0], enabled: i[1] }));
const out = {};
out.keys = [L.hostKey("localhost"), L.hostKey("http://localhost:11434/"), L.hostKey("LocalHost:11434"), L.hostKey("192.168.1.5"),
  L.hostKey("https://proxy.example/ollama/"), L.hostKey("http://[::1]:11434"), L.hostKey(""), L.hostKey("box:1")];
out.parse = [
  L.parseHosts("", ""),                                      // a new node
  L.parseHosts("[]", "myhost"),                              // an older workflow: its one address
  L.parseHosts('[{"address":"a","enabled":true},{"address":"b","enabled":false}]', "a"),
  L.parseHosts('["a","localhost","http://localhost:11434"]', ""),   // strings stand for ON rows, doubles dropped
  L.parseHosts('[{"address":"a","enabled":false},{"address":"b","enabled":false}]', ""),  // none ON: the first one is
  L.parseHosts("not json", "z"),
  L.parseHosts('[{"address":""},{"nothing":1},null,5]', "q"),
];
out.many = L.parseHosts(JSON.stringify(Array.from({ length: 50 }, (_, i) => "h" + i)), "").length;
out.add = [
  L.addHost(R("a"), "b"),
  L.addHost(R("a", ["b", false]), "B"),                      // there already: switched on, no double
  L.addHost(R("a"), "http://a:11434"),
  L.addHost(R("a"), "  "),
];
out.toggle = [
  L.toggleHost(R("a", "b"), 0),                              // b stays ON
  L.toggleHost(R("a", ["b", false]), 0),                     // the only ON one can not go off
  L.toggleHost(R("a", ["b", false]), 1),
  L.toggleHost(R("a"), 7),
];
out.remove = [
  L.removeAt(R("a", "b", "c"), 1),
  L.removeAt(R(["a", false], "b"), 1),                       // the only ON one went: a takes over
  L.removeAt(R("a"), 0),                                     // the last row: empty (the node shows its add button)
];
out.replace = [
  L.replaceAt(R("a", ["b", false]), 1, "c"),                 // keeps its place and OFF
  L.replaceAt(R("a", ["b", false]), 0, "b"),                 // on the list already: that row goes ON
  L.replaceAt(R("a"), 0, ""),
];
out.move = [L.moveRow(R("a", "b", "c"), 0, 2), L.moveRow(R("a", "b", "c"), 2, 0), L.moveRow(R("a", "b"), 0, 9)];
out.found = [
  L.addFound(R("localhost"), ["10.0.0.5", "10.0.0.9"]),            // before localhost, in the order found
  L.addFound(R("a", "localhost", "b"), ["10.0.0.5"]),              // localhost goes last, the others keep their order
  L.addFound(R("a", ["10.0.0.5", false]), ["10.0.0.5", "10.0.0.6"]),  // already there (even OFF): left alone
  L.addFound(R("a"), ["http://LOCALHOST:11434", "x", "x:11434"]),   // a found localhost is not added, no doubles
  L.addFound(R(["localhost", false], "a"), []),                     // nothing found: only localhost goes last
  L.addFound(R("a"), ["", "  ", null]),
  L.addFound(R("localhost"), Array.from({ length: 30 }, (_, i) => "10.0.1." + i)).length,
  L.addFound(R("localhost"), Array.from({ length: 30 }, (_, i) => "10.0.1." + i)).at(-1).address,
];
out.first = [L.firstOn(R(["a", false], "b")), L.firstOn([])];
out.serialize = L.serializeHosts(R("a", ["b", false]));
let ok = true;
for (let n = 0; n < 3000; n++) {
  let rows = n %% 2 ? R("a", "b", "c") : R("a");
  for (let step = 0; step < 14; step++) {
    const r = Math.random(), i = Math.floor(Math.random() * 6), name = "h" + Math.floor(Math.random() * 6);
    rows = r < 0.2 ? L.addHost(rows, name) : r < 0.4 ? L.toggleHost(rows, i) : r < 0.6 ? L.removeAt(rows, i) : r < 0.8 ? L.replaceAt(rows, i, name) : L.moveRow(rows, i, Math.floor(Math.random() * 6));
    if (rows.length && !rows.some((row) => row.enabled)) ok = false;
    if (new Set(rows.map((row) => L.hostKey(row.address))).size !== rows.length) ok = false;
  }
}
out.invariant = ok;
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "node is needed")
class TestHostListLogic(unittest.TestCase):
    def test_logic(self):
        url = json.dumps("file://" + LOGIC)
        done = subprocess.run([NODE, "--input-type=module", "-e", CHECKS % url], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)

        def rows(*items):
            return [{"address": i, "enabled": True} if isinstance(i, str) else {"address": i[0], "enabled": i[1]} for i in items]

        self.assertEqual(out["keys"], [
            "http://localhost:11434", "http://localhost:11434", "http://localhost:11434", "http://192.168.1.5:11434",
            "https://proxy.example/ollama", "http://[::1]:11434", "http://localhost:11434", "http://box:1"])
        self.assertEqual(out["parse"], [
            rows("localhost"), rows("myhost"), rows("a", ("b", False)), rows("a", "localhost"),
            rows("a", ("b", False)), rows("z"), rows("q")])
        self.assertEqual(out["many"], 16)
        self.assertEqual(out["add"], [rows("a", "b"), rows("a", "b"), rows("a"), rows("a")])
        self.assertEqual(out["toggle"], [rows(("a", False), "b"),
                                         rows("a", ("b", False)), rows("a", "b"), rows("a")])
        self.assertEqual(out["remove"], [rows("a", "c"), rows("a"), []])
        self.assertEqual(out["replace"], [rows("a", ("c", False)), rows("a", "b"), rows("a")])
        self.assertEqual(out["move"], [rows("b", "c", "a"), rows("c", "a", "b"), rows("a", "b")])
        self.assertEqual(out["found"], [
            rows("10.0.0.5", "10.0.0.9", "localhost"),
            rows("a", "b", "10.0.0.5", "localhost"),
            rows("a", ("10.0.0.5", False), "10.0.0.6"),
            rows("a", "x"),
            rows("a", ("localhost", False)),  # moved to the end, its OFF kept
            rows("a"),
            16, "localhost"])
        self.assertEqual(out["first"], ["b", "localhost"])
        self.assertEqual(out["serialize"], '[{"address":"a","enabled":true},{"address":"b","enabled":false}]')
        self.assertTrue(out["invariant"])


if __name__ == "__main__":
    unittest.main()
