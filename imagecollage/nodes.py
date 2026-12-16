import hashlib
import os

import folder_paths
import numpy as np
import torch

from ..imagepicker.nodes import MAX_SEED, resolve_image
from ..imagepicker.selection import PathError, clean_subfolder, list_pool
from .compose import build_collage
from .selection import (
    BACKGROUNDS,
    FITS,
    GAP_MAX,
    MAX_IMAGES,
    MODES,
    SIDE_MAX,
    SIDE_MIN,
    cell_rects,
    check_settings,
    parse_images,
    pick_many,
)


class BartImageCollage:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            # The manual list, one input-folder-relative path per line: written by the gallery on the node
            # (a text box would have to be typed on a phone), but a plain string so an API caller can send it too.
            "required": {"images": ("STRING", {"default": "", "multiline": True})},
            "optional": {
                "mode": (list(MODES), {"default": "manual"}),
                "count": ("INT", {"default": 4, "min": 1, "max": MAX_IMAGES}),
                # the pool of the random mode: an input-folder-relative folder ("" = the input folder itself)
                "folder": ("STRING", {"default": ""}),
                "include_subfolders": ("BOOLEAN", {"default": False}),
                "seed": ("INT", {"default": 0, "min": 0, "max": MAX_SEED, "control_after_generate": True}),
                # the collage: the side of the square, the space between cells, how a picture meets its cell
                "size": ("INT", {"default": 1024, "min": SIDE_MIN, "max": SIDE_MAX, "step": 64}),
                "gap": ("INT", {"default": 8, "min": 0, "max": GAP_MAX}),
                "fit": (list(FITS), {"default": "contain"}),
                "background": (list(BACKGROUNDS), {"default": "white"}),
            },
        }

    RETURN_TYPES = ("IMAGE", "STRING", "INT")
    RETURN_NAMES = ("IMAGE", "filenames", "count")
    FUNCTION = "build"
    CATEGORY = "Bart's nodes/Image"

    @staticmethod
    def _chosen(images, mode, count, folder, include_subfolders, seed):
        """The input-folder-relative paths this run puts in the collage, in grid order."""
        if mode == "random":
            try:
                files, _ = list_pool(folder_paths.get_input_directory(), folder, bool(include_subfolders))
            except NotADirectoryError:
                raise FileNotFoundError(f"folder not found in the input folder: {folder or '(input folder)'}") from None
            if not files:
                raise FileNotFoundError(f"no images in the random folder: {clean_subfolder(folder) or '(input folder)'}")
            return pick_many(files, count, seed)
        paths = parse_images(images)
        if not paths:
            raise ValueError("no images chosen - open the picker and choose some")
        return paths

    def build(self, images="", mode="manual", count=4, folder="", include_subfolders=False, seed=0, size=1024, gap=8,
              fit="contain", background="white"):
        problem = check_settings(mode, count, size, gap, fit, background)
        if problem:
            raise ValueError(problem)
        chosen = self._chosen(images, mode, count, folder, include_subfolders, seed)
        files = [resolve_image(path) for path in chosen]  # every file checked before any is decoded
        collage = build_collage(files, size, gap, fit, background)
        tensor = torch.from_numpy(np.asarray(collage, dtype=np.float32) / 255.0).unsqueeze(0)
        return (tensor, "\n".join(chosen), len(chosen))

    @classmethod
    def IS_CHANGED(cls, images="", mode="manual", count=4, folder="", include_subfolders=False, seed=0, size=1024,
                   gap=8, fit="contain", background="white", **_):
        try:
            chosen = cls._chosen(images, mode, count, folder, include_subfolders, seed)
            digest = hashlib.sha256(repr((mode, size, gap, fit, background)).encode("utf-8"))
            for path in chosen:
                stat = os.stat(resolve_image(path))
                digest.update(f"\x00{path}\x00{stat.st_mtime_ns}\x00{stat.st_size}".encode("utf-8"))
        except (PathError, FileNotFoundError, OSError, TypeError, ValueError):
            return float("nan")
        return digest.hexdigest()

    @classmethod
    def VALIDATE_INPUTS(cls, images=None, mode=None, count=None, folder=None, size=None, gap=None, fit=None,
                        background=None):
        # None = wired from another node, unknowable here. The checked inputs are named, so ComfyUI's own
        # range and combo checks are off for them: check_settings is their replacement.
        problem = check_settings(
            mode if mode is not None else MODES[0],
            count if count is not None else 1,
            size if size is not None else SIDE_MIN,
            gap if gap is not None else 0,
            fit if fit is not None else FITS[0],
            background if background is not None else "white",
        )
        if problem:
            return problem
        try:
            pictures = None
            if mode == "random":
                clean_subfolder(folder)
                pictures = count
            elif mode == "manual" and images is not None:
                pictures = len(parse_images(images))
                if pictures == 0:
                    return "no images chosen - open the picker and choose some"
            if pictures is not None and size is not None and gap is not None:
                cell_rects(pictures, size, gap)
        except (PathError, ValueError) as exc:
            return str(exc)
        return True
