"""Run by test_lora_bypass.py in a separate process, against a real ComfyUI: tiny model, real LoRA adapters, real bypass
hooks, real ModelPatcher. Prints one JSON line. Exit code 77 = ComfyUI or torch is not there.

usage: _bypass_real_check.py <ComfyUI folder> <the pack's lora_selector/bypass.py>
"""
import importlib.util
import json
import sys
import types

comfy_dir, bypass_file = sys.argv[1], sys.argv[2]
sys.argv = sys.argv[:1]  # comfy parses the command line when it is imported
sys.path.insert(0, comfy_dir)
try:
    import torch

    import comfy.model_management as mm
    import comfy.model_patcher as model_patcher
    import comfy.utils
    import comfy.weight_adapter.bypass  # noqa: F401  (a ComfyUI without bypass mode)
except Exception:
    sys.exit(77)

mm.get_torch_device = lambda: torch.device("cpu")
comfy.utils.unet_to_diffusers = lambda config: {}  # the tiny model has no diffusers layout
spec = importlib.util.spec_from_file_location("bart_bypass", bypass_file)
bypass = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bypass)

torch.manual_seed(0)


class Inner(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.diffusion_model = torch.nn.Sequential(torch.nn.Linear(8, 8), torch.nn.Linear(8, 8))
        self.model_config = types.SimpleNamespace(unet_config={})

    def forward(self, x):
        return self.diffusion_model(x)


inner = Inner()
cpu = torch.device("cpu")
patcher = model_patcher.ModelPatcher(inner, load_device=cpu, offload_device=cpu)
x = torch.randn(2, 8)
base = inner(x).clone()


def make_lora(layers=("0", "1")):
    sd = {}
    for layer in layers:
        sd[f"diffusion_model.{layer}.lora_A.weight"] = torch.randn(2, 8) * 0.5
        sd[f"diffusion_model.{layer}.lora_B.weight"] = torch.randn(8, 2) * 0.5
    return sd


def merged(loras):
    weights = {name: getattr(inner.diffusion_model, name).weight.detach().clone() for name in ("0", "1")}
    biases = {name: getattr(inner.diffusion_model, name).bias.detach().clone() for name in ("0", "1")}
    for sd, strength in loras:
        for name in ("0", "1"):
            a, b = sd.get(f"diffusion_model.{name}.lora_A.weight"), sd.get(f"diffusion_model.{name}.lora_B.weight")
            if a is not None:
                weights[name] = weights[name] + strength * (b @ a)
    out = x
    for name in ("0", "1"):
        out = out @ weights[name].T + biases[name]
    return out


first, second, third = make_lora(), make_lora(), make_lora(layers=("1",))
one, report_one = bypass.apply_lora(patcher, first, 0.7)
two, report_two = bypass.apply_lora(one, second, 1.3)
three, report_three = bypass.apply_lora(two, third, -0.5)
original_forwards = [inner.diffusion_model[i].forward for i in (0, 1)]

result = {"reports": [report_one, report_two, report_three], "untouched": list(patcher.injections) == []}
three.inject_model()
result["three_vs_merged"] = (inner(x) - merged([(first, 0.7), (second, 1.3), (third, -0.5)])).abs().max().item()
three.eject_model()
result["ejected_is_base"] = torch.equal(inner(x), base)
result["forward_restored"] = all(inner.diffusion_model[i].forward == original_forwards[i] for i in (0, 1))
one.inject_model()
result["one_vs_merged"] = (inner(x) - merged([(first, 0.7)])).abs().max().item()
one.eject_model()
two.patch_model()
result["two_patch_model_vs_merged"] = (inner(x) - merged([(first, 0.7), (second, 1.3)])).abs().max().item()
two.unpatch_model()
result["unpatched_is_base"] = torch.equal(inner(x), base)
result["stacked_differs_from_base"] = (merged([(first, 0.7), (second, 1.3)]) - base).abs().max().item()

# a LoRA that fits nothing in this model
none, report_none = bypass.apply_lora(patcher, {"diffusion_model.nope.lora_A.weight": torch.zeros(2, 8),
                                                 "diffusion_model.nope.lora_B.weight": torch.zeros(8, 2)}, 1.0)
result["nothing"] = report_none
result["nothing_has_no_injection"] = none.get_injections(bypass.KEY) is None
print(json.dumps(result))
