"""The Model Selector's list (one model ON, never none): plain functions in js/bart_model_list_logic.js, run under
`node` when it is installed. The rows themselves are checked in a real ComfyUI; see the README."""
import json
import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.abspath(__file__))
LOGIC = os.path.join(os.path.dirname(ROOT), "js", "bart_model_list_logic.js")
NODE = shutil.which("node")

CHECKS = r"""
import * as L from %s;
const S = (ids, active) => ({ ids, active });
const out = {};
out.parse = [
  L.parseModels("", ""),                                   // nothing yet
  L.parseModels("[]", "vae::a.safetensors"),               // a workflow from before the list: a list of one
  L.parseModels('["a","b","c"]', "b"),
  L.parseModels('["a","b"]', ""),                          // nothing ON saved: the first one takes it
  L.parseModels('["a","b"]', "z"),                         // the ON one is not on the list: added, and ON
  L.parseModels('["a","a",3,null,"","b"]', "a"),           // junk and doubles dropped
  L.parseModels("not json", "a"),
  L.parseModels('{"a":1}', "a"),
  L.parseModels(null, undefined),
];
out.many = L.parseModels(JSON.stringify(Array.from({ length: 100 }, (_, i) => "m" + i)), "m3").ids.length;
out.add = [
  L.addModel(S([], ""), "a"),                              // the first model is ON
  L.addModel(S(["a", "b"], "a"), "c"),                     // a new one is added and ON
  L.addModel(S(["a", "b"], "a"), "b"),                     // already there: no double, it goes ON
  L.addModel(S(["a"], "a"), ""),
];
out.activate = [
  L.activate(S(["a", "b"], "a"), "b"),
  L.activate(S(["a", "b"], "a"), "a"),                     // the ON one can not be switched off
  L.activate(S(["a", "b"], "a"), "zzz"),                   // not on the list: nothing
];
out.remove = [
  L.removeAt(S(["a", "b", "c"], "b"), 1),                  // ON one removed: the one that moved up
  L.removeAt(S(["a", "b", "c"], "c"), 2),                  // ON one was last: the one before
  L.removeAt(S(["a", "b", "c"], "a"), 2),                  // an OFF one: the ON one stays
  L.removeAt(S(["a"], "a"), 0),                            // the last one: empty
  L.removeAt(S(["a"], "a"), 5),
];
out.replace = [
  L.replaceAt(S(["a", "b"], "a"), 0, "x"),                 // the ON row keeps being ON
  L.replaceAt(S(["a", "b"], "a"), 1, "x"),                 // an OFF row stays OFF
  L.replaceAt(S(["a", "b"], "a"), 1, "a"),                 // a model of another row: that row goes ON, no double
  L.replaceAt(S(["a", "b"], "a"), 0, "b"),
];
out.move = [
  L.moveRow(S(["a", "b", "c"], "b"), 0, 2),
  L.moveRow(S(["a", "b", "c"], "b"), 2, 0),
  L.moveRow(S(["a", "b", "c"], "b"), 1, 1),
  L.moveRow(S(["a", "b", "c"], "b"), 0, 9),
];
out.serialize = L.serializeModels(S(["a", "b"], "a"));
// whatever is done, a non-empty list always has exactly one ON row that is on the list
const states = [S(["a", "b", "c"], "a"), S(["a"], "a")];
let ok = true;
for (let n = 0; n < 2000; n++) {
  let s = states[n %% 2];
  for (let step = 0; step < 12; step++) {
    const r = Math.random();
    const i = Math.floor(Math.random() * 5);
    const id = "m" + Math.floor(Math.random() * 6);
    s = r < 0.2 ? L.addModel(s, id) : r < 0.4 ? L.activate(s, s.ids[i] ?? id) : r < 0.6 ? L.removeAt(s, i) : r < 0.8 ? L.replaceAt(s, i, id) : L.moveRow(s, i, Math.floor(Math.random() * 5));
    if (s.ids.length ? !s.ids.includes(s.active) : s.active !== "") ok = false;
    if (new Set(s.ids).size !== s.ids.length) ok = false;
  }
}
out.invariant = ok;
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "node is needed")
class TestModelListLogic(unittest.TestCase):
    def test_logic(self):
        url = json.dumps("file://" + LOGIC)
        done = subprocess.run([NODE, "--input-type=module", "-e", CHECKS % url], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)

        def state(ids, active):
            return {"ids": ids, "active": active}

        self.assertEqual(out["parse"], [
            state([], ""),
            state(["vae::a.safetensors"], "vae::a.safetensors"),
            state(["a", "b", "c"], "b"),
            state(["a", "b"], "a"),
            state(["a", "b", "z"], "z"),
            state(["a", "b"], "a"),
            state(["a"], "a"),
            state(["a"], "a"),
            state([], ""),
        ])
        self.assertEqual(out["many"], 64)
        self.assertEqual(out["add"], [state(["a"], "a"), state(["a", "b", "c"], "c"), state(["a", "b"], "b"), state(["a"], "a")])
        self.assertEqual(out["activate"], [state(["a", "b"], "b"), state(["a", "b"], "a"), state(["a", "b"], "a")])
        self.assertEqual(out["remove"], [
            state(["a", "c"], "c"),
            state(["a", "b"], "b"),
            state(["a", "b"], "a"),
            state([], ""),
            state(["a"], "a"),
        ])
        self.assertEqual(out["replace"], [state(["x", "b"], "x"), state(["a", "x"], "a"), state(["a", "b"], "a"), state(["a", "b"], "b")])
        self.assertEqual(out["move"], [state(["b", "c", "a"], "b"), state(["c", "a", "b"], "b"), state(["a", "b", "c"], "b"), state(["a", "b", "c"], "b")])
        self.assertEqual(out["serialize"], '["a","b"]')
        self.assertTrue(out["invariant"])


if __name__ == "__main__":
    unittest.main()
