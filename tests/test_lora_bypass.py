"""Bypass mode of the Lora Selector: the hook order logic with stand-ins, the node's use of it with stand-ins, and (when a
ComfyUI with torch is found next to the pack, or named in BART_COMFYUI_PATH) the numbers against the real thing."""
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _pack import module  # noqa: E402
from test_lora_selector_node import Model, install  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PACK = os.path.dirname(HERE)


class FakeLayer:
    """A layer with a forward and a weight, like torch.nn.Linear to the hooks."""

    def __init__(self, base):
        self.weight = object()
        self.forward = lambda x: x + base


class FakeHook:
    """The behaviour of comfy's BypassForwardHook that matters here: wrap the layer's forward on inject, put back what
    was there on eject (so putting back in the wrong order leaves a wrapper behind)."""

    def __init__(self, module_, adapter, multiplier=1.0):
        self.module, self.adapter, self.multiplier, self.original = module_, adapter, multiplier, None

    def inject(self):
        self.original = self.module.forward
        self.module.forward = lambda x: self.original(x) + self.adapter * self.multiplier

    def eject(self):
        self.module.forward = self.original


class FakeInjection:
    def __init__(self, inject, eject):
        self.inject, self.eject = inject, eject


def tree():
    root = types.SimpleNamespace()
    root.blocks = [FakeLayer(0), FakeLayer(0)]
    root.head = types.SimpleNamespace(proj=FakeLayer(0))
    return root


class TestInjection(unittest.TestCase):
    def setUp(self):
        self.bypass = module("lora_selector.bypass")

    def test_layers_are_found_by_their_dotted_key(self):
        root = tree()
        self.assertIs(self.bypass.find_module(root, "blocks.1"), root.blocks[1])
        self.assertIs(self.bypass.find_module(root, "head.proj"), root.head.proj)
        for bad in ("blocks.7", "nope", "head.nope.x", ""):
            self.assertIsNone(self.bypass.find_module(root, bad), bad)

    def test_several_loras_on_one_layer_add_up_and_come_off_cleanly(self):
        root = tree()
        layer = root.blocks[0]
        original = layer.forward
        injection, hooks = self.bypass.make_injection(
            [("blocks.0", 10, 1.0), ("blocks.0", 100, 0.5), ("head.proj", 7, 2.0)], root, FakeHook, FakeInjection)
        self.assertEqual(len(hooks), 3)
        injection.inject(None)
        self.assertEqual(layer.forward(1), 1 + 10 + 50)  # both LoRAs, not just the last
        self.assertEqual(root.head.proj.forward(0), 14)
        injection.eject(None)
        self.assertIs(layer.forward, original)  # the first wrapper is gone as well
        self.assertEqual(layer.forward(1), 1)

    def test_the_wrong_order_would_leave_a_wrapper_behind(self):
        # what removing the hooks in the order they went on does: the reason the ejecting here is reversed
        layer = FakeLayer(0)
        original = layer.forward
        first, second = FakeHook(layer, 1), FakeHook(layer, 2)
        first.inject()
        second.inject()
        first.eject()
        second.eject()
        self.assertIsNot(layer.forward, original)

    def test_layers_the_model_does_not_have_get_no_hook(self):
        root = tree()
        _, hooks = self.bypass.make_injection(
            [("blocks.0", 1, 1.0), ("blocks.9", 1, 1.0), ("head", 1, 1.0)], root, FakeHook, FakeInjection)  # `head` has no weight
        self.assertEqual(len(hooks), 1)


class TestNodeInBypassMode(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for name in ("a.safetensors", "b.safetensors"):
            with open(os.path.join(self.tmp.name, name), "wb") as handle:
                handle.write(b"x")
        modules, self.calls = install(self.tmp.name, True)
        patcher = mock.patch.dict(sys.modules, modules)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.nodes = module("lora_selector.nodes")
        self.bypass = module("lora_selector.bypass")
        self.node = self.nodes.LoraSelector()
        self.bypassed = []

        def fake_apply(model, lora, strength):
            self.bypassed.append((lora["file"], strength))
            return model.with_("bypass:" + lora["file"], strength), self.report

        self.report = {"layers": 5, "patches": 0, "missing": 0}
        patch = mock.patch.object(self.nodes.bypass_mode, "apply_lora", fake_apply)
        patch.start()
        self.addCleanup(patch.stop)

    def stack(self, *rows):
        return json.dumps([{"name": n, "enabled": True, "strength_model": s, "strength_clip": c} for n, s, c in rows])

    def run_node(self, text, **kwargs):
        out = self.node.apply(Model("model"), text, Model("clip"), **kwargs)
        self.ui = out["ui"]["notes"]
        return out["result"][:3]

    def test_every_lora_goes_through_bypass_in_order_and_the_clip_is_left_alone(self):
        model, clip, names = self.run_node(self.stack(("a.safetensors", 0.8, 0.3), ("b.safetensors", 1.2, None)), bypass=True)
        self.assertEqual(self.bypassed, [("a.safetensors", 0.8), ("b.safetensors", 1.2)])
        self.assertEqual(model.applied, [("bypass:a.safetensors", 0.8), ("bypass:b.safetensors", 1.2)])
        self.assertEqual(clip.applied, [])  # untouched, though apply_to_clip is on
        self.assertEqual(names, "a, b")
        self.assertTrue(any("model only" in line for line in self.ui))
        self.assertFalse([c for c in self.calls if c[0] == "apply"])  # the ordinary loader was not used

    def test_off_is_the_ordinary_way(self):
        for flag in (False, None):  # an older workflow holds nothing or a null
            self.bypassed.clear()
            model, clip, _ = self.run_node(self.stack(("a.safetensors", 0.8, 0.3)), bypass=flag)
            self.assertEqual(self.bypassed, [])
            self.assertEqual(model.applied, [("a.safetensors", 0.8)])
            self.assertEqual(clip.applied, [("a.safetensors", 0.3)])

    def test_the_clip_note_is_not_there_when_the_clip_was_not_going_to_get_it(self):
        self.run_node(self.stack(("a.safetensors", 1.0, None)), bypass=True, apply_to_clip=False)
        self.assertFalse(any("model only" in line for line in self.ui))

    def test_a_row_with_no_model_strength_is_skipped(self):
        model, _, _ = self.run_node(self.stack(("a.safetensors", 0.0, 0.5), ("b.safetensors", 1.0, None)), bypass=True)
        self.assertEqual(self.bypassed, [("b.safetensors", 1.0)])

    def test_a_lora_that_fits_nothing_is_said_so(self):
        self.report = {"layers": 0, "patches": 0, "missing": 12}
        self.run_node(self.stack(("a.safetensors", 1.0, None)), bypass=True)
        self.assertTrue(any("a.safetensors: matches no layer" in line for line in self.ui))
        self.report = {"layers": 8, "patches": 0, "missing": 3}
        self.run_node(self.stack(("a.safetensors", 1.0, None)), bypass=True)
        self.assertTrue(any("3 parts of it have no layer" in line for line in self.ui))

    def test_a_comfyui_without_bypass_mode_gives_a_clear_error(self):
        def refuse(*_):
            raise self.nodes.bypass_mode.BypassUnavailable("bypass mode needs a newer ComfyUI")

        with mock.patch.object(self.nodes.bypass_mode, "apply_lora", refuse):
            with self.assertRaisesRegex(RuntimeError, "newer ComfyUI. Switch bypass off"):
                self.run_node(self.stack(("a.safetensors", 1.0, None)), bypass=True)

    def test_the_switch_is_the_last_input_and_changes_what_the_node_is_asked_again(self):
        self.assertEqual(list(self.nodes.LoraSelector.INPUT_TYPES()["optional"]), ["clip", "apply_to_clip", "bypass"])
        changed = self.nodes.LoraSelector.IS_CHANGED
        text = self.stack(("a.safetensors", 1.0, None))
        self.assertNotEqual(changed(text, bypass=True), changed(text, bypass=False))
        self.assertEqual(changed(text), changed(text, bypass=False))


def comfyui_folder():
    candidates = [os.environ.get("BART_COMFYUI_PATH", ""), os.path.join(os.path.dirname(PACK), "ComfyUI"),
                  os.path.abspath(os.path.join(PACK, "..", ".."))]
    return next((c for c in candidates if c and os.path.isfile(os.path.join(c, "comfy", "lora.py"))), None)


class TestAgainstRealComfyUI(unittest.TestCase):
    """Real LoRA adapters, real hooks and a real ModelPatcher on a tiny two-layer model, in a process of its own."""

    @classmethod
    def setUpClass(cls):
        folder = comfyui_folder()
        if folder is None:
            raise unittest.SkipTest("no ComfyUI folder found (set BART_COMFYUI_PATH)")
        done = subprocess.run(
            [sys.executable, os.path.join(HERE, "_bypass_real_check.py"), folder, os.path.join(PACK, "lora_selector", "bypass.py")],
            capture_output=True, text=True, timeout=300, cwd=tempfile.gettempdir())
        if done.returncode == 77:
            raise unittest.SkipTest("this python has no torch / this ComfyUI no bypass mode")
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.result = json.loads(done.stdout.strip().splitlines()[-1])

    def test_three_loras_add_up_exactly_like_merged_weights(self):
        self.assertLess(self.result["three_vs_merged"], 1e-5)
        self.assertLess(self.result["one_vs_merged"], 1e-5)
        self.assertLess(self.result["two_patch_model_vs_merged"], 1e-5)  # through the patcher's own load / unload
        self.assertGreater(self.result["stacked_differs_from_base"], 0.1)  # the check is not trivially true

    def test_taking_them_off_gives_the_original_layers_back(self):
        self.assertTrue(self.result["ejected_is_base"])
        self.assertTrue(self.result["forward_restored"])
        self.assertTrue(self.result["unpatched_is_base"])

    def test_the_model_it_started_from_is_not_changed(self):
        self.assertTrue(self.result["untouched"])

    def test_the_reports_count_layers(self):
        self.assertEqual([r["layers"] for r in self.result["reports"]], [2, 2, 1])
        self.assertEqual(self.result["nothing"]["layers"], 0)
        self.assertTrue(self.result["nothing_has_no_injection"])


if __name__ == "__main__":
    unittest.main()
