"""Image Collage Picker: the chosen list, the seeded pick, the grid, the drawing, the node, and the preview's layout (JS) agreeing with it."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _pack import module  # noqa: E402

selection = module("imagecollage.selection")
PathError = module("imagepicker.selection").PathError

HAS_DEPS = all(importlib.util.find_spec(name) is not None for name in ("torch", "numpy", "PIL"))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node")


class TestParseImages(unittest.TestCase):
    def test_one_path_per_line_in_order_without_blanks_or_repeats(self):
        text = "a/one.png\r\n\n  two.JPG \na/one.png\nb/c/three.webp\n"
        self.assertEqual(selection.parse_images(text), ["a/one.png", "two.JPG", "b/c/three.webp"])

    def test_empty_and_none(self):
        self.assertEqual(selection.parse_images(""), [])
        self.assertEqual(selection.parse_images(None), [])

    def test_a_path_that_leaves_the_input_folder_is_refused(self):
        for bad in ("../x.png", "/etc/x.png", "a/../../x.png", "a\x00b.png"):
            with self.subTest(bad=bad), self.assertRaises(PathError):
                selection.parse_images(bad)

    def test_only_image_files(self):
        with self.assertRaises(PathError):
            selection.parse_images("notes.txt")

    def test_backslashes_are_separators(self):
        self.assertEqual(selection.parse_images("a\\b.png"), ["a/b.png"])

    def test_the_limit(self):
        ok = "\n".join(f"{i}.png" for i in range(selection.MAX_IMAGES))
        self.assertEqual(len(selection.parse_images(ok)), selection.MAX_IMAGES)
        with self.assertRaises(ValueError):
            selection.parse_images(ok + "\nmore.png")


class TestPickMany(unittest.TestCase):
    FILES = [f"f{i}.png" for i in range(30)]

    def test_same_seed_same_files_in_the_same_order(self):
        self.assertEqual(selection.pick_many(self.FILES, 5, 7), selection.pick_many(self.FILES, 5, 7))

    def test_different_files_and_the_right_number(self):
        picked = selection.pick_many(self.FILES, 12, 3)
        self.assertEqual(len(picked), 12)
        self.assertEqual(len(set(picked)), 12)
        self.assertTrue(set(picked) <= set(self.FILES))

    def test_seeds_give_different_picks(self):
        picks = {tuple(selection.pick_many(self.FILES, 4, seed)) for seed in range(20)}
        self.assertGreater(len(picks), 10)

    def test_more_than_the_pool_takes_all_of_it(self):
        self.assertEqual(sorted(selection.pick_many(self.FILES[:3], 10, 1)), sorted(self.FILES[:3]))

    def test_never_more_than_the_limit(self):
        many = [f"{i}.png" for i in range(200)]
        self.assertEqual(len(selection.pick_many(many, 500, 1)), selection.MAX_IMAGES)

    def test_a_prefix_of_the_larger_pick(self):
        # asking for fewer with the same seed keeps the first ones: the count can be changed without a reshuffle
        self.assertEqual(selection.pick_many(self.FILES, 3, 9), selection.pick_many(self.FILES, 6, 9)[:3])

    def test_empty_pool(self):
        self.assertEqual(selection.pick_many([], 4, 1), [])

    def test_a_known_pick_stays_put(self):
        # the pick is a hash, not random.sample: it must not change with the Python version, or saved seeds would
        self.assertEqual(selection.pick_many(["a.png", "b.png", "c.png", "d.png"], 2, 0), ["b.png", "c.png"])


class TestGrid(unittest.TestCase):
    def test_shapes(self):
        shapes = {n: selection.grid_shape(n) for n in (1, 2, 3, 4, 5, 6, 7, 9, 10, 64)}
        self.assertEqual(shapes, {1: (1, 1), 2: (2, 1), 3: (2, 2), 4: (2, 2), 5: (3, 2), 6: (3, 2), 7: (3, 3),
                                  9: (3, 3), 10: (4, 3), 64: (8, 8)})

    def test_no_cells_is_an_error(self):
        with self.assertRaises(ValueError):
            selection.grid_shape(0)

    def test_four_cells_in_a_square(self):
        rects = selection.cell_rects(4, 1000, 0)
        self.assertEqual(rects, [(0, 0, 500, 500), (500, 0, 500, 500), (0, 500, 500, 500), (500, 500, 500, 500)])

    def test_the_gap_is_between_cells_and_around_the_grid(self):
        rects = selection.cell_rects(4, 1000, 10)
        width = (1000 - 30) // 2
        self.assertEqual(rects[0], (10, 10, width, width))
        self.assertEqual(rects[3], (10 + width + 10, 10 + width + 10, width, width))

    def test_two_images_are_two_tall_cells(self):
        rects = selection.cell_rects(2, 1000, 0)
        self.assertEqual(rects, [(0, 0, 500, 1000), (500, 0, 500, 1000)])

    def test_a_short_last_row_is_centred(self):
        rects = selection.cell_rects(5, 900, 0)  # 3 + 2
        self.assertEqual([rect[:2] for rect in rects], [(0, 0), (300, 0), (600, 0), (150, 450), (450, 450)])

    def test_cells_never_overlap_or_leave_the_square(self):
        for count in range(1, selection.MAX_IMAGES + 1):
            rects = selection.cell_rects(count, 1024, 8)
            for index, (x, y, width, height) in enumerate(rects):
                self.assertTrue(0 <= x and x + width <= 1024 and 0 <= y and y + height <= 1024, (count, index))
                for other in rects[index + 1:]:
                    apart = x + width <= other[0] or other[0] + other[2] <= x or y + height <= other[1] or other[1] + other[3] <= y
                    self.assertTrue(apart, (count, index))

    def test_cells_too_small_are_refused_with_a_hint(self):
        with self.assertRaises(ValueError) as caught:
            selection.cell_rects(64, 256, 30)
        self.assertIn("raise the size", str(caught.exception))


class TestCheckSettings(unittest.TestCase):
    def test_good(self):
        self.assertIsNone(selection.check_settings("manual", 1, 1024, 8, "contain", "white"))
        self.assertIsNone(selection.check_settings("random", 64, 4096, 0, "cover", "black"))

    def test_bad(self):
        for args in (("fixed", 1, 1024, 8, "contain", "white"), ("manual", 1, 100, 8, "contain", "white"),
                     ("manual", 1, 9999, 8, "contain", "white"), ("manual", 1, 1024, 99, "contain", "white"),
                     ("manual", 1, 1024, 8, "stretch", "white"), ("manual", 1, 1024, 8, "contain", "pink"),
                     ("random", 0, 1024, 8, "contain", "white"), ("random", 65, 1024, 8, "contain", "white")):
            with self.subTest(args=args):
                self.assertIsNotNone(selection.check_settings(*args))

    def test_count_only_matters_for_random(self):
        self.assertIsNone(selection.check_settings("manual", 0, 1024, 8, "contain", "white"))


@unittest.skipUnless(HAS_DEPS, "torch, numpy and Pillow are needed")
class TestCompose(unittest.TestCase):
    def setUp(self):
        from PIL import Image

        self.Image = Image
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.compose = module("imagecollage.compose")

    def make(self, name, size, colour, mode="RGB"):
        path = os.path.join(self.tmp.name, name)
        self.Image.new(mode, size, colour).save(path)
        return path

    def test_four_pictures_land_in_their_cells(self):
        paths = [self.make(f"{i}.png", (40, 40), colour) for i, colour in enumerate(((255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)))]
        out = self.compose.build_collage(paths, 256, 0, "contain", "black")
        self.assertEqual(out.size, (256, 256))
        self.assertEqual(out.getpixel((10, 10)), (255, 0, 0))
        self.assertEqual(out.getpixel((200, 10)), (0, 255, 0))
        self.assertEqual(out.getpixel((10, 200)), (0, 0, 255))
        self.assertEqual(out.getpixel((200, 200)), (255, 255, 0))

    def test_contain_keeps_the_whole_picture_and_pads_with_the_background(self):
        wide = self.make("wide.png", (200, 100), (255, 0, 0))
        out = self.compose.build_collage([wide], 256, 0, "contain", "white")
        self.assertEqual(out.getpixel((128, 128)), (255, 0, 0))
        self.assertEqual(out.getpixel((128, 5)), (255, 255, 255))  # a band above
        self.assertEqual(out.getpixel((128, 250)), (255, 255, 255))  # and below

    def test_cover_fills_the_cell(self):
        wide = self.make("wide.png", (200, 100), (255, 0, 0))
        out = self.compose.build_collage([wide], 256, 0, "cover", "white")
        for point in ((2, 2), (253, 2), (2, 253), (253, 253), (128, 128)):
            self.assertEqual(out.getpixel(point), (255, 0, 0))

    def test_transparency_shows_the_background(self):
        clear = self.make("clear.png", (50, 50), (255, 0, 0, 0), mode="RGBA")
        out = self.compose.build_collage([clear], 256, 0, "contain", "gray")
        self.assertEqual(out.getpixel((128, 128)), (127, 127, 127))

    def test_an_exif_rotated_photo_is_upright(self):
        path = os.path.join(self.tmp.name, "rot.jpg")
        picture = self.Image.new("RGB", (100, 50), (255, 0, 0))
        exif = self.Image.Exif()
        exif[274] = 6  # rotate 90 clockwise: the picture is really 50 wide, 100 tall
        picture.save(path, exif=exif)
        with self.compose.load_picture(path, (0, 0, 0)) as loaded:
            self.assertEqual(loaded.size, (50, 100))

    def test_only_the_first_frame_of_an_animation(self):
        path = os.path.join(self.tmp.name, "anim.gif")
        first = self.Image.new("RGB", (30, 30), (255, 0, 0))
        second = self.Image.new("RGB", (30, 30), (0, 0, 255))
        first.save(path, save_all=True, append_images=[second], duration=50, loop=0)
        out = self.compose.build_collage([path], 256, 0, "contain", "black")
        r, _, b = out.getpixel((128, 128))
        self.assertGreater(r, 200)
        self.assertLess(b, 60)

    def test_a_missing_or_broken_file_is_an_error_not_a_blank_cell(self):
        broken = os.path.join(self.tmp.name, "broken.png")
        with open(broken, "wb") as handle:
            handle.write(b"not an image")
        with self.assertRaises(Exception):
            self.compose.build_collage([broken], 256, 0, "contain", "white")


@unittest.skipUnless(HAS_DEPS, "torch, numpy and Pillow are needed")
class TestNode(unittest.TestCase):
    def setUp(self):
        from PIL import Image

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        fake = types.ModuleType("folder_paths")
        fake.get_input_directory = lambda: self.tmp.name
        # not mock.patch.dict(sys.modules): restoring that snapshot would unload torch, and importing it twice crashes
        sys.modules["folder_paths"] = fake
        self.addCleanup(sys.modules.pop, "folder_paths", None)
        for name in ("imagepicker.nodes", "imagecollage.nodes"):
            sys.modules.pop(f"random_image_pack_under_test.{name}", None)
        self.node = module("imagecollage.nodes").BartImageCollage
        for name, colour in (("faces/a.png", (255, 0, 0)), ("faces/b.png", (0, 255, 0)), ("faces/c.png", (0, 0, 255)),
                             ("faces/deep/d.png", (255, 255, 0)), ("top.png", (9, 9, 9))):
            path = os.path.join(self.tmp.name, *name.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            Image.new("RGB", (40, 60), colour).save(path)

    def run_node(self, **kwargs):
        return self.node().build(**kwargs)

    def test_manual_list_makes_a_square_batch_of_one(self):
        image, names, count = self.run_node(images="faces/a.png\nfaces/b.png\nfaces/c.png", size=512)
        self.assertEqual(tuple(image.shape), (1, 512, 512, 3))
        self.assertEqual(str(image.dtype), "torch.float32")
        self.assertEqual((names, count), ("faces/a.png\nfaces/b.png\nfaces/c.png", 3))
        self.assertTrue(0.0 <= float(image.min()) and float(image.max()) <= 1.0)

    def test_the_order_of_the_list_is_the_order_in_the_grid(self):
        image, names, _ = self.run_node(images="faces/b.png\nfaces/a.png", size=256, gap=0)
        # two tall cells: the left one is the first name (green), the right one the second (red)
        left, right = image[0, 128, 64], image[0, 128, 192]
        self.assertGreater(float(left[1]), 0.9)
        self.assertGreater(float(right[0]), 0.9)
        self.assertEqual(names.split("\n"), ["faces/b.png", "faces/a.png"])

    def test_random_takes_count_different_images_of_the_folder_and_follows_the_seed(self):
        first = self.run_node(mode="random", folder="faces", count=2, seed=5, size=256)
        again = self.run_node(mode="random", folder="faces", count=2, seed=5, size=256)
        self.assertEqual(first[1], again[1])
        self.assertEqual(first[2], 2)
        self.assertEqual(len(set(first[1].split("\n"))), 2)
        self.assertTrue(all(name.startswith("faces/") and "deep" not in name for name in first[1].split("\n")))
        seen = {self.run_node(mode="random", folder="faces", count=2, seed=s, size=256)[1] for s in range(12)}
        self.assertGreater(len(seen), 1)

    def test_random_with_subfolders_and_more_than_the_pool(self):
        _, names, count = self.run_node(mode="random", folder="faces", include_subfolders=True, count=10, seed=1, size=256)
        self.assertEqual(count, 4)
        self.assertIn("faces/deep/d.png", names.split("\n"))

    def test_errors_say_what_to_do(self):
        with self.assertRaisesRegex(ValueError, "no images chosen"):
            self.run_node(images="")
        with self.assertRaisesRegex(FileNotFoundError, "not found"):
            self.run_node(images="faces/missing.png")
        with self.assertRaisesRegex(FileNotFoundError, "no images in the random folder: nope"):
            self.run_node(mode="random", folder="nope")
        os.makedirs(os.path.join(self.tmp.name, "empty"))
        with self.assertRaisesRegex(FileNotFoundError, "no images"):
            self.run_node(mode="random", folder="empty")
        with self.assertRaises(PathError):
            self.run_node(images="../outside.png")
        from PIL import Image

        for index in range(20):
            Image.new("RGB", (8, 8)).save(os.path.join(self.tmp.name, f"many{index}.png"))
        with self.assertRaisesRegex(ValueError, "raise the size"):
            self.run_node(images="\n".join(f"many{index}.png" for index in range(20)), size=256, gap=60)

    def test_is_changed_follows_files_and_settings_and_is_nan_when_unreadable(self):
        node = self.node
        base = dict(images="faces/a.png\nfaces/b.png", size=256)
        same = node.IS_CHANGED(**base)
        self.assertEqual(same, node.IS_CHANGED(**base))
        self.assertNotEqual(same, node.IS_CHANGED(images="faces/b.png\nfaces/a.png", size=256))
        self.assertNotEqual(same, node.IS_CHANGED(**{**base, "gap": 0}))
        self.assertNotEqual(same, node.IS_CHANGED(**{**base, "fit": "cover"}))
        path = os.path.join(self.tmp.name, "faces", "a.png")
        stamp = os.stat(path).st_mtime_ns
        os.utime(path, ns=(stamp + 5_000_000_000, stamp + 5_000_000_000))
        self.assertNotEqual(same, node.IS_CHANGED(**base))
        self.assertNotEqual(node.IS_CHANGED(images="faces/missing.png"), node.IS_CHANGED(images="faces/missing.png"))  # nan
        self.assertNotEqual(node.IS_CHANGED(images=""), node.IS_CHANGED(images=""))
        r1 = node.IS_CHANGED(mode="random", folder="faces", count=2, seed=1)
        self.assertEqual(r1, node.IS_CHANGED(mode="random", folder="faces", count=2, seed=1))
        self.assertNotEqual(r1, node.IS_CHANGED(mode="random", folder="faces", count=2, seed=2))

    def test_validate_inputs(self):
        v = self.node.VALIDATE_INPUTS
        self.assertIs(v(images="faces/a.png", mode="manual", size=1024, gap=8), True)
        self.assertIs(v(mode="random", folder="faces", count=4, size=1024, gap=8), True)
        self.assertIs(v(), True)  # everything wired from other nodes
        self.assertIn("no images chosen", v(images="", mode="manual"))
        self.assertIsInstance(v(images="../x.png", mode="manual"), str)
        self.assertIsInstance(v(mode="random", folder="../up", count=2), str)
        self.assertIsInstance(v(mode="grid"), str)
        self.assertIsInstance(v(mode="random", count=0), str)
        self.assertIsInstance(v(size=100), str)
        self.assertIsInstance(v(mode="random", count=64, size=256, gap=60), str)
        self.assertIs(v(images="", mode=None), True)  # the mode comes from elsewhere: the list can't be judged

    def test_input_types_keep_the_list_first_and_new_widgets_last(self):
        types_ = self.node.INPUT_TYPES()
        self.assertEqual(list(types_["required"]), ["images"])
        self.assertEqual(list(types_["optional"]), ["mode", "count", "folder", "include_subfolders", "seed", "size", "gap", "fit", "background"])
        self.assertEqual(self.node.RETURN_NAMES, ("IMAGE", "filenames", "count"))


@unittest.skipUnless(NODE, "node is needed")
class TestPreviewLayoutMatchesTheNode(unittest.TestCase):
    """The preview is drawn by js/bart_collage_logic.js: its cells must be exactly where the node puts the pictures."""

    SCRIPT = r"""
import { cellRects, gridShape, parseList, formatList, describe } from %s;
const out = { rects: {}, shapes: {}, none: cellRects(64, 256, 30) };
for (const [count, side, gap] of %s) out.rects[[count, side, gap].join()] = cellRects(count, side, gap).map((r) => [r.x, r.y, r.width, r.height]);
for (const n of [1, 2, 3, 5, 10, 64]) out.shapes[n] = gridShape(n);
out.list = parseList(" a.png\r\n\nb/c.png\na.png\n");
out.text = formatList(["a.png", "b.png"]);
out.zero = cellRects(0, 1024, 8);
out.described = [describe(0, 1024), describe(1, 1024), describe(5, 512)];
console.log(JSON.stringify(out));
"""

    def test_same_cells_as_python(self):
        cases = [(c, s, g) for c in (1, 2, 3, 4, 5, 6, 7, 10, 17, 33, 64) for s in (512, 1024, 2048) for g in (0, 8, 30)]
        script = self.SCRIPT % (json.dumps("file://" + os.path.join(ROOT, "js", "bart_collage_logic.js")), json.dumps(cases))
        done = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)
        for count, side, gap in cases:
            try:
                expected = [list(rect) for rect in selection.cell_rects(count, side, gap)]
            except ValueError:
                self.fail(f"python refused {count},{side},{gap} that js accepted")
            self.assertEqual(out["rects"][f"{count},{side},{gap}"], expected, (count, side, gap))
        self.assertIsNone(out["none"])
        self.assertIsNone(out["zero"])
        self.assertEqual(out["shapes"], {str(n): list(selection.grid_shape(n)) for n in (1, 2, 3, 5, 10, 64)})
        self.assertEqual(out["list"], ["a.png", "b/c.png"])
        self.assertEqual(out["text"], "a.png\nb.png")
        self.assertEqual(out["described"], ["no images chosen", "1 image · 1×1 grid · 1024×1024", "5 images · 3×2 grid · 512×512"])


if __name__ == "__main__":
    unittest.main()
