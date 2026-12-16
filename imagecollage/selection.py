"""Which images the collage uses and where each one goes (pure logic, standard library only)."""
import hashlib
import math

from ..imagepicker.selection import PathError, is_image_name, split_image_path

MODES = ("manual", "random")
# the most images one collage holds: a square of 64 is 8 x 8 cells, already small at a normal size
MAX_IMAGES = 64
# a cell under this many pixels a side is not a picture any more
MIN_CELL = 16
SIDE_MIN, SIDE_MAX = 256, 4096
GAP_MAX = 64
FITS = ("contain", "cover")
BACKGROUNDS = {"white": (255, 255, 255), "gray": (127, 127, 127), "black": (0, 0, 0)}


def parse_images(text):
    """The manual list: one input-folder-relative path per line, in the order given, duplicates dropped.

    Raises PathError for a path that leaves the input folder or is not an image file name, and
    ValueError when there are more than MAX_IMAGES.
    """
    seen = set()
    paths = []
    for line in (text or "").replace("\r", "\n").split("\n"):
        line = line.strip()
        if not line:
            continue
        subfolder, filename = split_image_path(line)  # PathError: '..', absolute, NUL, bare dots
        if not is_image_name(filename):
            raise PathError(f"not an image file: {filename}")
        path = f"{subfolder}/{filename}" if subfolder else filename
        if path in seen:
            continue
        seen.add(path)
        paths.append(path)
    if len(paths) > MAX_IMAGES:
        raise ValueError(f"at most {MAX_IMAGES} images fit in one collage, {len(paths)} were chosen")
    return paths


def pick_many(files, count, seed):
    """`count` different files of `files` that `seed` selects (all of them when there are fewer).

    Every file gets a number from a hash of the seed and its own path and the smallest ones win, so the
    same seed always gives the same files in the same order (on any Python version), neighbouring seeds
    look unrelated, and the order is itself shuffled: it decides the position in the collage.
    """
    count = max(0, min(int(count), MAX_IMAGES, len(files)))
    prefix = f"{int(seed)}\x00".encode("utf-8")
    ranked = sorted(files, key=lambda path: hashlib.sha256(prefix + path.encode("utf-8")).digest())
    return ranked[:count]


def grid_shape(count):
    """(columns, rows) of the smallest near-square grid that holds `count` cells."""
    if count < 1:
        raise ValueError("a collage needs at least one image")
    columns = math.ceil(math.sqrt(count))
    return columns, math.ceil(count / columns)


def cell_rects(count, side, gap):
    """[(x, y, width, height)] for each image, row by row, inside a `side` x `side` square.

    The grid fills the square (cells are as wide and tall as the square allows, so 2 images are two tall
    cells and 5 images are 3 + 2 in two rows); a last row with fewer cells is centred. `gap` is the space
    between cells and around the grid. A ValueError says when the cells would be too small to be pictures.
    """
    columns, rows = grid_shape(count)
    width = (side - gap * (columns + 1)) // columns
    height = (side - gap * (rows + 1)) // rows
    if width < MIN_CELL or height < MIN_CELL:
        raise ValueError(
            f"{count} images in a {side}px square with a {gap}px gap leave cells of {max(width, 0)}x{max(height, 0)}px: "
            "raise the size, lower the gap or choose fewer images"
        )
    rects = []
    for index in range(count):
        row, column = divmod(index, columns)
        in_row = min(columns, count - row * columns)
        shift = (columns - in_row) * (width + gap) / 2
        # floor(v + .5), not round(): the same rounding as the preview's Math.round (js/bart_collage_logic.js)
        rects.append((math.floor(gap + column * (width + gap) + shift + 0.5), gap + row * (height + gap), width, height))
    return rects


def check_settings(mode, count, side, gap, fit, background):
    """An error message for settings the node cannot run with, else None."""
    if mode not in MODES:
        return f"mode must be one of {', '.join(MODES)}"
    if fit not in FITS:
        return f"fit must be one of {', '.join(FITS)}"
    if background not in BACKGROUNDS:
        return f"background must be one of {', '.join(BACKGROUNDS)}"
    if not SIDE_MIN <= side <= SIDE_MAX:
        return f"size must be between {SIDE_MIN} and {SIDE_MAX}"
    if not 0 <= gap <= GAP_MAX:
        return f"gap must be between 0 and {GAP_MAX}"
    if mode == "random" and not 1 <= count <= MAX_IMAGES:
        return f"count must be between 1 and {MAX_IMAGES}"
    return None
