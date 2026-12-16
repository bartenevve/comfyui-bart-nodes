"""Draw the collage: each image decoded, fitted into its cell and pasted (Pillow, one image in memory at a time)."""
from PIL import Image

from .. import imageload
from ..imagepicker.thumbs import MAX_PIXELS
from .selection import BACKGROUNDS, cell_rects


def load_picture(path, background):
    """The first frame of an image file as an upright RGB picture; transparency is laid over `background`."""
    with imageload.open_image(path) as image:
        if image.width * image.height > MAX_PIXELS:
            raise ValueError(f"{path}: {image.width}x{image.height} is over the {MAX_PIXELS // 1_000_000} megapixel limit")
        frame = imageload.eight_bit(imageload.upright(image))
        if "transparency" in frame.info and "A" not in frame.getbands():
            frame = frame.convert("RGBA")
        if "A" in frame.getbands():
            rgba = frame.convert("RGBA")
            return Image.alpha_composite(Image.new("RGBA", rgba.size, (*background, 255)), rgba).convert("RGB")
        return frame.convert("RGB")


def fit_picture(picture, width, height, fit):
    """`picture` resized to sit in a width x height cell: all of it (contain) or filling the cell, cropped (cover)."""
    ratio = (max if fit == "cover" else min)(width / picture.width, height / picture.height)
    new_width = max(1, round(picture.width * ratio))
    new_height = max(1, round(picture.height * ratio))
    resized = picture.resize((new_width, new_height), Image.Resampling.LANCZOS)
    if fit == "cover":
        left, top = (new_width - width) // 2, (new_height - height) // 2
        resized = resized.crop((left, top, left + width, top + height))
    return resized


def build_collage(paths, side, gap, fit, background):
    """A `side` x `side` RGB picture holding the images at `paths` in a near-square grid (see selection.cell_rects)."""
    colour = BACKGROUNDS[background]
    canvas = Image.new("RGB", (side, side), colour)
    for path, (x, y, width, height) in zip(paths, cell_rects(len(paths), side, gap)):
        with load_picture(path, colour) as picture:
            placed = fit_picture(picture, width, height, fit)
        canvas.paste(placed, (x + (width - placed.width) // 2, y + (height - placed.height) // 2))
        placed.close()
    return canvas
