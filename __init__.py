import logging

logger = logging.getLogger(__name__)

NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

# Each sub-package is isolated: one failing import (a missing optional
# dependency, a broken environment) disables just that node instead of
# taking the whole pack down - see CONTRIBUTING.md.

try:
    from .nodes import LoadRandomImage
    from . import routes  # noqa: F401  registers the aiohttp routes on import

    NODE_CLASS_MAPPINGS["LoadRandomImage"] = LoadRandomImage
    NODE_DISPLAY_NAME_MAPPINGS["LoadRandomImage"] = "Bart's Load Random Image \U0001f3b2"
except Exception:
    logger.exception("comfyui-bart-nodes: LoadRandomImage failed to load, skipping it")

try:
    from .booru.nodes import LoadRandomBooruImage
    from .booru import routes as booru_routes  # noqa: F401  registers /random_booru

    NODE_CLASS_MAPPINGS["LoadRandomBooruImage"] = LoadRandomBooruImage
    NODE_DISPLAY_NAME_MAPPINGS["LoadRandomBooruImage"] = "Bart's Load Random Booru Image \U0001f3b2"
except Exception:
    logger.exception("comfyui-bart-nodes: LoadRandomBooruImage failed to load, skipping it")

try:
    from .prompts52.nodes import LoadRandom52Prompt
    from .prompts52 import routes as prompts52_routes  # noqa: F401  registers /random_prompts52

    NODE_CLASS_MAPPINGS["LoadRandom52Prompt"] = LoadRandom52Prompt
    NODE_DISPLAY_NAME_MAPPINGS["LoadRandom52Prompt"] = "Bart's Load Random Prompt (52prompts) \U0001f3b2"
except Exception:
    logger.exception("comfyui-bart-nodes: LoadRandom52Prompt failed to load, skipping it")

try:
    from .yue2.nodes import YuE2Generate, YuE2ModelLoader, YuE2Plan

    NODE_CLASS_MAPPINGS["YuE2ModelLoader"] = YuE2ModelLoader
    NODE_CLASS_MAPPINGS["YuE2Plan"] = YuE2Plan
    NODE_CLASS_MAPPINGS["YuE2Generate"] = YuE2Generate
    NODE_DISPLAY_NAME_MAPPINGS["YuE2ModelLoader"] = "Bart's YuE2 Model Loader \U0001f3b5"
    NODE_DISPLAY_NAME_MAPPINGS["YuE2Plan"] = "Bart's YuE2 Plan Score \U0001f3b5"
    NODE_DISPLAY_NAME_MAPPINGS["YuE2Generate"] = "Bart's YuE2 Generate Song \U0001f3b5"
except Exception:
    logger.exception("comfyui-bart-nodes: YuE2 nodes failed to load, skipping them")

try:
    from .model_selector.nodes import ModelSelector
    from .model_selector import routes as model_selector_routes  # noqa: F401  registers /model_selector

    NODE_CLASS_MAPPINGS["ModelSelector"] = ModelSelector
    NODE_DISPLAY_NAME_MAPPINGS["ModelSelector"] = "Bart's Model Selector \U0001f9e9"
except Exception:
    logger.exception("comfyui-bart-nodes: ModelSelector failed to load, skipping it")

try:
    from .format_detector.nodes import FormatDetector

    NODE_CLASS_MAPPINGS["FormatDetector"] = FormatDetector
    NODE_DISPLAY_NAME_MAPPINGS["FormatDetector"] = "Bart's Format Detector \U0001f4d0"
except Exception:
    logger.exception("comfyui-bart-nodes: FormatDetector failed to load, skipping it")

try:
    # a V3 node (ComfyUI's own dynamic "autogrow" inputs): older ComfyUI versions lack it and skip only this node
    from .simple_concat.nodes import SimpleConcatenate

    NODE_CLASS_MAPPINGS["BartSimpleConcatenate"] = SimpleConcatenate
    NODE_DISPLAY_NAME_MAPPINGS["BartSimpleConcatenate"] = "Bart's Simple concatenate \U0001f517"
except Exception:
    logger.exception("comfyui-bart-nodes: Simple concatenate failed to load (needs a ComfyUI with dynamic inputs), skipping it")

try:
    from .lora_selector.nodes import LoraSelector
    from .lora_selector import routes as lora_selector_routes  # noqa: F401  registers /lora_selector

    NODE_CLASS_MAPPINGS["LoraSelector"] = LoraSelector
    NODE_DISPLAY_NAME_MAPPINGS["LoraSelector"] = "Bart's Lora Selector \U0001f39b\ufe0f"
except Exception:
    logger.exception("comfyui-bart-nodes: LoraSelector failed to load, skipping it")

try:
    from .ollama_chat.nodes import BartEasyOllama, BartEasyOllamaSimple
    from .ollama_chat import routes as ollama_chat_routes  # noqa: F401  registers /easy_ollama

    NODE_CLASS_MAPPINGS["BartEasyOllama"] = BartEasyOllama
    NODE_DISPLAY_NAME_MAPPINGS["BartEasyOllama"] = "Bart's Easy Ollama (Advanced) \U0001f999"
    NODE_CLASS_MAPPINGS["BartEasyOllamaSimple"] = BartEasyOllamaSimple
    NODE_DISPLAY_NAME_MAPPINGS["BartEasyOllamaSimple"] = "Bart's Easy Ollama (Simple) \U0001f999"
except Exception:
    logger.exception("comfyui-bart-nodes: BartEasyOllama failed to load, skipping it")

try:
    from .voxcpm_tts.nodes import VoxCPMGenerate, VoxCPMModelLoader

    NODE_CLASS_MAPPINGS["VoxCPMModelLoader"] = VoxCPMModelLoader
    NODE_CLASS_MAPPINGS["VoxCPMGenerate"] = VoxCPMGenerate
    NODE_DISPLAY_NAME_MAPPINGS["VoxCPMModelLoader"] = "Bart's VoxCPM Model Loader \U0001f5e3\ufe0f"
    NODE_DISPLAY_NAME_MAPPINGS["VoxCPMGenerate"] = "Bart's VoxCPM Speak (TTS / voice clone) \U0001f5e3\ufe0f"
except Exception:
    logger.exception("comfyui-bart-nodes: VoxCPM nodes failed to load, skipping them")

try:
    from .anatomy.nodes import AnatomyDefectFilter

    NODE_CLASS_MAPPINGS["AnatomyDefectFilter"] = AnatomyDefectFilter
    NODE_DISPLAY_NAME_MAPPINGS["AnatomyDefectFilter"] = "Bart's Anatomy Defect Filter (Ollama) \U0001f50d"
except Exception:
    logger.exception("comfyui-bart-nodes: AnatomyDefectFilter failed to load, skipping it")

try:
    from .minimaxh3prompt.nodes import MiniMaxH3Prompt
    from .minimaxh3prompt import routes as minimaxh3prompt_routes  # noqa: F401  registers /minimax_h3

    NODE_CLASS_MAPPINGS["MiniMaxH3Prompt"] = MiniMaxH3Prompt
    NODE_DISPLAY_NAME_MAPPINGS["MiniMaxH3Prompt"] = "Bart's MiniMax H3 Prompt Helper (Ollama/Clip) \U0001f3ac"
except Exception:
    logger.exception("comfyui-bart-nodes: MiniMaxH3Prompt failed to load, skipping it")

try:
    from .smartload.nodes import SmartLoadImage

    NODE_CLASS_MAPPINGS["SmartLoadImage"] = SmartLoadImage
    NODE_DISPLAY_NAME_MAPPINGS["SmartLoadImage"] = "Bart's Smart Load Image (Crop) \u2702\ufe0f"
except Exception:
    logger.exception("comfyui-bart-nodes: SmartLoadImage failed to load, skipping it")

try:
    from .imagepicker.nodes import ImagePicker
    from .imagepicker import routes as imagepicker_routes  # noqa: F401  registers /image_picker

    NODE_CLASS_MAPPINGS["ImagePicker"] = ImagePicker
    NODE_DISPLAY_NAME_MAPPINGS["ImagePicker"] = "Bart's Image Picker (input folder) \U0001f5bc\ufe0f"
except Exception:
    logger.exception("comfyui-bart-nodes: ImagePicker failed to load, skipping it")

try:
    from .imagecollage.nodes import BartImageCollage
    from .imagepicker import routes as imagepicker_routes_for_collage  # noqa: F401  the thumbnails come from /image_picker/thumb
    from .imagecollage import routes as imagecollage_routes  # noqa: F401  registers /image_collage

    NODE_CLASS_MAPPINGS["BartImageCollage"] = BartImageCollage
    NODE_DISPLAY_NAME_MAPPINGS["BartImageCollage"] = "Bart's Image Collage Picker (square) \U0001f532"
except Exception:
    logger.exception("comfyui-bart-nodes: BartImageCollage failed to load, skipping it")

try:
    from .latenttrim.nodes import WanLatentTrim

    NODE_CLASS_MAPPINGS["WanLatentTrim"] = WanLatentTrim
    NODE_DISPLAY_NAME_MAPPINGS["WanLatentTrim"] = "Bart's WAN Latent Trim Start \U0001f39e\ufe0f"
except Exception:
    logger.exception("comfyui-bart-nodes: WanLatentTrim failed to load, skipping it")

WEB_DIRECTORY = "./js"

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
