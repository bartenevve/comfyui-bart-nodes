"""LoRAs applied in *bypass* mode, and stackable.

ComfyUI's "Load LoRA (Bypass, Model Only) (for debugging)" does not change the model's weights. It wraps the forward of
each layer the LoRA touches: `output = layer(x) + lora(x)`. That is what you want for quantised / GGUF models, for models
that are offloaded, and to compare a LoRA with the same LoRA merged into the weights.

Chaining that core node (or `comfy.sd.load_bypass_lora_for_models`) for several LoRAs does NOT work, though, in two ways:

* every call stores its hooks under the same key, `"bypass_lora"`, of the model patcher and so *replaces* what the
  previous LoRA put there: of three LoRAs in a row only the last one is left, with no message;
* its manager keeps one adapter per layer, and when the hooks of two LoRAs on one layer are removed in the order they were
  put in, the layer keeps the wrapper of the first one for good.

So this module keeps the list of everything that was applied (on the model patcher, as an attachment), builds ONE
injection from the whole list every time, and removes the hooks in the reverse order. The core pieces that do the real
work (reading the LoRA file into adapters, the forward hook) are the ones ComfyUI itself uses.

Everything that needs `comfy` is imported inside the functions: the pack can be imported without it (the tests do).
"""
import logging

logger = logging.getLogger("comfyui-bart-nodes")

KEY = "bart_bypass_loras"  # the key of the injection and of the attachment on the model patcher


class BypassUnavailable(RuntimeError):
    """This ComfyUI has no bypass mode for LoRAs."""


def _core():
    try:
        import comfy.lora
        import comfy.lora_convert
        import comfy.patcher_extension
        import comfy.sd
        import comfy.weight_adapter
        from comfy.weight_adapter.bypass import BypassForwardHook
    except ImportError as exc:
        raise BypassUnavailable(f"bypass mode needs a newer ComfyUI ({exc})") from None
    if not hasattr(comfy.sd, "load_bypass_lora_for_models"):
        raise BypassUnavailable("bypass mode needs a newer ComfyUI (no load_bypass_lora_for_models)")
    return comfy, BypassForwardHook


def find_module(root, key):
    """The submodule of `root` at the dotted `key` ("diffusion_model.blocks.0.attn.q"), or None."""
    module = root
    try:
        for part in key.split("."):
            module = module[int(part)] if part.isdigit() else getattr(module, part)
    except (AttributeError, IndexError, KeyError, TypeError):
        return None
    return module


def has_weight(root, key):
    module = find_module(root, key)
    return module is not None and hasattr(module, "weight")


def make_injection(specs, root, hook_class, injection_class):
    """One injection for [(layer key, adapter, strength)], in the order they were applied.

    The hooks go on in that order and come off in the reverse one, so layers that have several LoRAs end up exactly as
    they were. Returns (injection, hooks); a layer that is not in the model or has no weight gets no hook.
    """
    hooks = [
        hook_class(find_module(root, key), adapter, multiplier=strength)
        for key, adapter, strength in specs
        if has_weight(root, key)
    ]

    def inject(_patcher=None):
        for hook in hooks:
            hook.inject()

    def eject(_patcher=None):
        for hook in reversed(hooks):
            hook.eject()

    return injection_class(inject=inject, eject=eject), hooks


def apply_lora(model, lora, strength):
    """`model` (a ModelPatcher) with the LoRA `lora` (a state dict) applied in bypass mode at `strength`.

    The input model is not touched; the LoRAs already applied to it this way stay. Returns (model, report) where the
    report counts what this LoRA did: `layers` (hooked), `patches` (weight differences and biases: those are merged, as
    in core's bypass mode) and `missing` (parts of the LoRA that the model has no layer for).
    """
    comfy, hook_class = _core()
    key_map = comfy.lora.model_lora_keys_unet(model.model, {})
    loaded = comfy.lora.load_lora(comfy.lora_convert.convert_lora(lora), key_map)

    adapters, plain = {}, {}
    for key, patch in loaded.items():
        (adapters if isinstance(patch, comfy.weight_adapter.WeightAdapterBase) else plain)[key] = patch

    patched = model.clone()
    merged = set(patched.add_patches(plain, strength)) if plain else set()
    state_keys = set(patched.model.state_dict().keys())
    new = [
        (key[: -len(".weight")] if key.endswith(".weight") else key, adapter, strength)
        for key, adapter in adapters.items()
        if key in state_keys
    ]
    hooked = [spec for spec in new if has_weight(patched.model, spec[0])]
    missing = (len(adapters) - len(hooked)) + sum(1 for key in plain if key not in merged)

    specs = list(patched.get_attachment(KEY) or []) + hooked
    patched.set_attachments(KEY, specs)  # a new list every time: clones share the old one
    if hooked:
        injection, _hooks = make_injection(specs, patched.model, hook_class, comfy.patcher_extension.PatcherInjection)
        patched.set_injections(KEY, [injection])
    return patched, {"layers": len(hooked), "patches": len(merged), "missing": missing}
