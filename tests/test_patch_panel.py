"""The Patch Panel node's decisions (pair count, slot names, types): plain functions in js/bart_patch_panel_logic.js,
run under `node` when it is installed. The canvas side (links followed through the node, slots added and removed) is
checked in a real ComfyUI; see the README."""
import json
import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGIC = os.path.join(ROOT, "js", "bart_patch_panel_logic.js")
NODE = shutil.which("node")

CHECKS = r"""
import { desiredPairs, slotLabel, pickType, MAX_PAIRS } from %s;
const out = {};
out.pairs = [
  desiredPairs([]),                               // nothing yet: one free pair
  desiredPairs([false]),
  desiredPairs([true]),                           // the only pair is used: a second, free one
  desiredPairs([true, true, false]),              // the free one after the last used
  desiredPairs([true, false, true, false, false]),// a hole in the middle stays, trailing free ones are dropped
  desiredPairs(new Array(200).fill(true)),
];
out.max = MAX_PAIRS;
out.labels = [
  slotLabel([], "in 1"),
  slotLabel(["positive"], "in 1"),
  slotLabel(["positive", "positive"], "in 1"),
  slotLabel(["positive", "negative", "seed"], "in 1"),
  slotLabel(["", "  ", null, undefined, "latent"], "in 1"),
  slotLabel(null, "in 2"),
];
out.types = [
  pickType("MODEL", ["CLIP"]),
  pickType(null, ["CLIP", "VAE"]),
  pickType("*", ["*", "VAE"]),
  pickType("", []),
  pickType(undefined, undefined),
];
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "node is needed")
class TestPatchPanelLogic(unittest.TestCase):
    def test_logic(self):
        url = json.dumps("file://" + LOGIC)
        done = subprocess.run([NODE, "--input-type=module", "-e", CHECKS % url], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)
        self.assertEqual(out["pairs"], [1, 1, 2, 3, 4, out["max"]])
        self.assertEqual(out["labels"], ["in 1", "positive", "positive", "positive +2", "latent", "in 2"])
        self.assertEqual(out["types"], ["MODEL", "CLIP", "VAE", "*", "*"])


if __name__ == "__main__":
    unittest.main()
