import base64
import hashlib
import io

from . import client


def encode_images(images, max_side=client.DEFAULT_IMAGE_MAX_SIDE, quality=92):
    """ComfyUI IMAGE ([batch, height, width, channels], floats 0..1) -> (base64 JPEGs, "WxH" labels).

    Each frame of the batch is one image for the model. A frame whose long side is over `max_side`
    is scaled down first (vision models shrink big photos themselves; sending them whole only makes
    the request huge).
    """
    import numpy as np
    from PIL import Image

    array = images.detach().cpu().numpy() if hasattr(images, "detach") else np.asarray(images)
    if array.ndim == 3:  # a single frame
        array = array[None]
    if array.ndim != 4 or array.shape[0] == 0:
        raise ValueError(f"expected an IMAGE batch [batch, height, width, channels], got shape {tuple(array.shape)}")
    encoded, labels = [], []
    for frame in array:
        pixels = (np.clip(np.nan_to_num(frame), 0.0, 1.0) * 255.0 + 0.5).astype("uint8")
        if pixels.shape[-1] == 1:
            pixels = np.repeat(pixels, 3, axis=-1)
        image = Image.fromarray(pixels[..., :3], "RGB")
        longest = max(image.size)
        if longest > max_side:
            scale = max_side / longest
            image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.LANCZOS)
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=quality)
        encoded.append(base64.b64encode(buffer.getvalue()).decode("ascii"))
        labels.append(f"{image.width}x{image.height}")
    return encoded, labels


# The widgets of the node in the order the frontend saves them in `widgets_values` (the pictures input is a socket)
WIDGET_ORDER = ("address", "model", "prompt", "settings", "answer", "think")


def put_answer_in_workflow(extra_pnginfo, unique_id, answer):
    """Write `answer` into this node's saved widgets inside the workflow that ComfyUI is about to embed in the files.

    The frontend serializes the workflow when a run is queued, before there is an answer; the save nodes then
    embed that copy. `extra_pnginfo` is the very object they read, and this node runs before them (they need its
    text), so changing it here puts the answer in the files made by this run. Returns True when it was written.
    Touches nothing it does not recognise (no workflow, a node inside a subgraph, widgets saved as a dict).
    """
    try:
        workflow = extra_pnginfo.get("workflow") if isinstance(extra_pnginfo, dict) else None
        for node in (workflow or {}).get("nodes", []):
            if isinstance(node, dict) and str(node.get("id")) == str(unique_id) and node.get("type") == "BartEasyOllama":
                values = node.get("widgets_values")
                if not isinstance(values, list):
                    return False
                index = WIDGET_ORDER.index("answer")
                while len(values) <= index:
                    values.append("")
                values[index] = answer
                return True
    except (AttributeError, TypeError, ValueError):
        return False
    return False


class BartEasyOllama:
    """The full Ollama call ("Advanced"): servers, model, prompt, optional images, a JSON of options, a think choice and
    a saved answer that is kept with the workflow (and skips Ollama while it is filled)."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "hidden": {"unique_id": "UNIQUE_ID", "extra_pnginfo": "EXTRA_PNGINFO"},
            "required": {
                "address": ("STRING", {"default": client.DEFAULT_ADDRESS}),
                "model": ("STRING", {"default": ""}),
                "prompt": ("STRING", {"default": "", "multiline": True}),
            },
            "optional": {
                "images": ("IMAGE",),
                "settings": ("STRING", {"default": client.DEFAULT_SETTINGS, "multiline": True}),
                # appended after `settings` on purpose: widgets_values are positional, so older workflows keep loading
                "answer": ("STRING", {
                    "default": "",
                    "multiline": True,
                    "tooltip": "Empty: the run asks Ollama and writes the answer here. Not empty: Ollama is skipped and this text "
                               "is the answer. It is saved with the workflow and can be edited; the button fills it ahead of a run.",
                }),
                "think": (list(client.THINK_CHOICES), {
                    "default": "default",
                    "tooltip": "Reasoning before the answer. default: nothing is sent (the model decides, or a think in settings). "
                               "off / on: Ollama's think false / true. low / medium / high: a level, for the models that have levels "
                               "(gpt-oss). The test button asks the chosen model whether it works.",
                }),
                "use_answer": ("BOOLEAN", {
                    "default": True,
                    "tooltip": "On: a filled answer box is the answer and Ollama is skipped. Off: the box is not used, every run asks "
                               "Ollama and the new answer replaces what was in the box.",
                }),
                # the servers, in the order they are asked (a JSON list kept by the frontend, which also keeps `address` =
                # the first one that is switched on). Appended last: widgets_values are positional.
                "addresses": ("STRING", {
                    "default": "[]",
                    "tooltip": "The Ollama servers in the order they are asked: the next one is tried when a server does not "
                               "answer, is busy (HTTP 429 / 503) or does not have the model. Empty: only `address`.",
                }),
                # last in the list, so older workflows keep loading; on the node it sits above the prompt
                "system": ("STRING", {
                    "default": "",
                    "multiline": True,
                    "tooltip": "The system prompt: instructions for the model, sent ahead of the prompt. Type it here or connect "
                               "a text from another node. Filled, it replaces a \"system\" written in settings.",
                }),
            },
        }

    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("text", "debug")
    FUNCTION = "execute"
    CATEGORY = "Bart's nodes/Text"

    @classmethod
    def IS_CHANGED(cls, settings=client.DEFAULT_SETTINGS, answer="", use_answer=True, **_):
        if use_answer is not False and (answer or "").strip():
            # a saved answer is what the node outputs: stable, so nothing downstream is redone for nothing
            return hashlib.sha256(b"kept\0" + answer.encode("utf-8")).hexdigest()
        # A random seed (none, or negative) means every queue should be a new answer; a fixed one gives the
        # same answer for the same inputs, which ComfyUI may then reuse. (A linked, unknown `settings` is
        # treated as random: better one request too many than a stale answer.)
        try:
            options, _top, _node = client.parse_settings(settings)
        except client.SettingsError:
            return float("nan")
        if client.is_random_seed(options):
            return float("nan")
        return hashlib.sha256(settings.encode("utf-8")).hexdigest()

    @classmethod
    def VALIDATE_INPUTS(cls, address=None, model=None, prompt=None, settings=None, answer=None, think=None, use_answer=None,
                        addresses=None):
        # None = wired from another node, unknowable until execution
        if use_answer is not False and answer is not None and answer.strip():
            return True  # nothing will be sent, so the request fields do not matter
        if think is not None and think not in client.THINK_CHOICES:
            return f"think must be one of {', '.join(client.THINK_CHOICES)}"
        try:
            if address is not None:
                client.normalize_address(address)
            if addresses is not None:
                client.parse_hosts(addresses, address or "")
            if model is not None and not model.strip():
                return "model is empty"
            if prompt is not None and not prompt.strip():
                return "prompt is empty"
            if settings is not None:
                _, _, node = client.parse_settings(settings)
                client.node_number(node, "timeout", client.DEFAULT_TIMEOUT, 1)
                client.node_number(node, "image_max_side", client.DEFAULT_IMAGE_MAX_SIDE, 16)
        except client.SettingsError as exc:
            return str(exc)
        return True

    def execute(self, address, model, prompt, images=None, settings=client.DEFAULT_SETTINGS, answer="", think="default",
                use_answer=True, addresses="[]", system="", unique_id=None, extra_pnginfo=None):
        if use_answer is not False and (answer or "").strip():
            kept = answer.strip()
            return {"result": (kept, f"saved answer used: {len(kept)} characters from the answer box, Ollama was not called")}
        text, debug = self.chat(address, model, prompt, images, settings, think, addresses, system)
        if not text:
            # nothing to keep: the box stays as it is, and the frontend (the Generate button) is told why
            reason = next((line for line in debug.splitlines() if line.startswith("ERROR")), "Ollama sent an empty answer")
            return {"ui": {"problem": [reason]}, "result": (text, debug)}
        # the files this run makes carry the answer too (see put_answer_in_workflow); the frontend fills the box
        put_answer_in_workflow(extra_pnginfo, unique_id, text)
        return {"ui": {"answer": [text]}, "result": (text, debug)}

    def chat(self, address, model, prompt, images=None, settings=client.DEFAULT_SETTINGS, think="default", addresses="[]",
             system=""):
        prelude = []
        encoded = []
        if images is not None:
            try:
                _, _, node = client.parse_settings(settings)
                max_side = client.node_number(node, "image_max_side", client.DEFAULT_IMAGE_MAX_SIDE, 16)
                encoded, labels = encode_images(images, int(max_side))
                prelude.append("images sent: " + ", ".join(labels))
            except (client.SettingsError, ValueError, TypeError, AttributeError) as exc:
                return ("", f"ERROR: the images could not be prepared: {exc}")
        text, debug = client.run(address, model, prompt, encoded, settings, think if think in client.THINK_CHOICES else "default", addresses, system)
        return (text, "\n".join(prelude + [debug]) if prelude else debug)


class BartEasyOllamaSimple(BartEasyOllama):
    """The short form ("Simple"): a prompt, the servers and the model (both chosen with buttons in the frontend) and the
    settings. No saved answer, no think choice (a `think` in the settings does the same), no buttons that run the node.

    Same engine as the Advanced node, so the servers are tried in order and the settings mean the same. `address`,
    `model` and `addresses` are ordinary string inputs that the frontend hides behind the buttons; they stay inputs so a
    workflow, the API format and a link from another node can still set them.
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "address": ("STRING", {"default": client.DEFAULT_ADDRESS}),
                "model": ("STRING", {"default": ""}),
                "prompt": ("STRING", {"default": "", "multiline": True}),
            },
            "optional": {
                "images": ("IMAGE",),
                "settings": ("STRING", {"default": client.DEFAULT_SETTINGS, "multiline": True}),
                "addresses": ("STRING", {
                    "default": "[]",
                    "tooltip": "The Ollama servers in the order they are asked: the next one is tried when a server does not "
                               "answer, is busy (HTTP 429 / 503) or does not have the model. Empty: only `address`.",
                }),
            },
        }

    def execute(self, address, model, prompt, images=None, settings=client.DEFAULT_SETTINGS, addresses="[]"):
        return self.chat(address, model, prompt, images, settings, "default", addresses)
