import { app } from "../../scripts/app.js";
import {
    IMAGE_ACCEPT,
    IMAGE_EXTENSIONS,
    openImageGallery,
    splitPath,
    thumbBucket,
    thumbUrl,
    uploadToInput,
} from "./bart_image_gallery.js";
import { BACKGROUND_CSS, MAX_IMAGES, cellRects, describe, formatList, parseList } from "./bart_collage_logic.js";

const NODE_NAME = "BartImageCollage";
const MODES = [
    ["manual", "🖼 Manual"],
    ["random", "🎲 Random"],
];
const MAX_SEED = 0x7fffffff;
const MAX_PREVIEW = 340;

function isImageFile(file) {
    return IMAGE_EXTENSIONS.test(file.name);
}

// hide a widget without removing it: an unknown type is not drawn, its value still serializes
function setWidgetHidden(widget, hidden) {
    if (hidden) {
        if (widget.origType === undefined) {
            widget.origType = widget.type;
            widget.origComputeSize = widget.computeSize;
        }
        widget.type = "image_collage_hidden";
        widget.computeSize = () => [0, -4];
    } else if (widget.origType !== undefined) {
        widget.type = widget.origType;
        widget.computeSize = widget.origComputeSize;
        widget.origType = undefined;
    }
    const el = widget.element || widget.inputEl;
    if (el && el.style) el.style.display = hidden ? "none" : "";
    widget.hidden = hidden;
}

function makeButton(label) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.style.cssText =
        "min-height:44px;padding:0 12px;font-size:16px;border-radius:10px;border:1px solid #555;background:#2c2c2e;" +
        "color:#eee;cursor:pointer;touch-action:manipulation;-webkit-tap-highlight-color:transparent;";
    return button;
}

function show(element, visible, display = "") {
    element.style.display = visible ? display : "none";
}

async function fetchPick(subfolder, recursive, seed, count) {
    const params = new URLSearchParams({ subfolder, recursive: recursive ? "1" : "0", seed: String(seed), count: String(count) });
    const resp = await fetch("/image_collage/pick?" + params.toString());
    const data = await resp.json();
    if (!resp.ok || data.error) throw new Error(data.error || "HTTP " + resp.status);
    return data;
}

app.registerExtension({
    name: "comfyui.image_collage",
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_NAME) return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = onNodeCreated ? onNodeCreated.apply(this, arguments) : undefined;
            const node = this;
            const byName = (name) => (node.widgets || []).find((w) => w.name === name);
            const imagesWidget = byName("images");
            const modeWidget = byName("mode");
            const countWidget = byName("count");
            const folderWidget = byName("folder");
            const subWidget = byName("include_subfolders");
            const seedWidget = byName("seed");
            const sizeWidget = byName("size");
            const gapWidget = byName("gap");
            const fitWidget = byName("fit");
            const backgroundWidget = byName("background");
            const all = [imagesWidget, modeWidget, countWidget, folderWidget, subWidget, seedWidget, sizeWidget, gapWidget, fitWidget, backgroundWidget];
            if (all.some((widget) => !widget)) {
                console.warn("BartImageCollage: a widget was converted to an input; skipping the picker UI.");
                return result;
            }
            for (const widget of [imagesWidget, modeWidget, folderWidget, subWidget]) setWidgetHidden(widget, true);

            const mode = () => (MODES.some(([value]) => value === modeWidget.value) ? modeWidget.value : "manual");
            const setValue = (widget, value) => {
                widget.value = value;
                if (widget.callback) widget.callback(value);
            };

            // ---- DOM: modes, pool, square preview, buttons -----------------------
            const box = document.createElement("div");
            box.style.cssText = "display:flex;flex-direction:column;gap:6px;width:100%;box-sizing:border-box;padding:2px 0;";

            const seg = document.createElement("div");
            seg.style.cssText = "display:flex;gap:6px;";
            const segButtons = MODES.map(([value, text]) => {
                const button = makeButton(text);
                button.style.flex = "1";
                button.style.fontSize = "14px";
                button.style.padding = "0 6px";
                button.addEventListener("click", () => setMode(value));
                seg.appendChild(button);
                return [value, button];
            });

            const poolRow = document.createElement("div");
            poolRow.style.cssText = "display:flex;gap:6px;align-items:center;";
            const poolChip = makeButton("");
            poolChip.style.cssText += "flex:1;min-width:0;text-align:left;font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;";
            const subLabel = document.createElement("label");
            subLabel.style.cssText = "display:flex;align-items:center;gap:6px;min-height:44px;font-size:14px;white-space:nowrap;cursor:pointer;";
            const subBox = document.createElement("input");
            subBox.type = "checkbox";
            subBox.style.cssText = "width:20px;height:20px;margin:0;";
            subLabel.append(subBox, "subfolders");
            poolRow.append(poolChip, subLabel);

            // the square the collage will be, drawn with the same cell layout the node uses
            const previewBox = document.createElement("div");
            previewBox.style.cssText =
                "position:relative;width:100%;max-width:" + MAX_PREVIEW + "px;aspect-ratio:1/1;margin:0 auto;box-sizing:border-box;" +
                "border:1px solid #444;border-radius:6px;overflow:hidden;cursor:pointer;background:#fff;";
            const placeholder = document.createElement("div");
            placeholder.style.cssText =
                "position:absolute;inset:0;display:flex;align-items:center;justify-content:center;padding:16px;text-align:center;" +
                "font-size:14px;color:#888;";
            const label = document.createElement("div");
            label.style.cssText = "font-size:12px;opacity:.8;text-align:center;word-break:break-all;min-height:16px;";

            const row = document.createElement("div");
            row.style.cssText = "display:flex;gap:6px;";
            const choose = makeButton("🖼 Choose images");
            choose.style.flex = "1";
            const clear = makeButton("🗑");
            clear.title = "Clear the list";
            const upload = makeButton("＋");
            upload.title = "Upload images and add them";
            const dice = makeButton("🎲");
            dice.title = "A new random seed";
            row.append(choose, clear, upload, dice);
            const fileInput = document.createElement("input");
            fileInput.type = "file";
            fileInput.accept = IMAGE_ACCEPT;
            fileInput.multiple = true;
            fileInput.style.display = "none";
            box.append(seg, poolRow, previewBox, label, row, fileInput);

            const previewSide = () => Math.max(160, Math.min(MAX_PREVIEW, node.size[0] - 28));
            const domWidget = node.addDOMWidget("image_collage_ui", "image_collage", box, {
                serialize: false,
                getMinHeight: () => 150 + (mode() === "random" ? 50 : 0) + previewSide(),
            });
            // right after the hidden list, so the picker draws above the native widgets
            node.widgets.splice(node.widgets.indexOf(domWidget), 1);
            node.widgets.splice(node.widgets.indexOf(imagesWidget) + 1, 0, domWidget);

            // ---- state ----------------------------------------------------------
            let pool = { picked: [], count: null, truncated: false, error: "" };
            let poolToken = 0;
            let drawn = "";

            const listed = () => parseList(imagesWidget.value);
            const countValue = () => Math.max(1, Math.min(MAX_IMAGES, Number(countWidget.value) || 1));
            const shownPaths = () => (mode() === "random" ? pool.picked : listed());

            function showPlaceholder(text) {
                previewBox.replaceChildren(placeholder);
                placeholder.textContent = text;
                drawn = "";
            }

            // the preview, redrawn only when what it shows changed (a redraw would reload every thumbnail)
            function drawPreview() {
                const paths = shownPaths();
                const side = Number(sizeWidget.value) || 1024;
                const gap = Number(gapWidget.value) || 0;
                const fit = fitWidget.value === "cover" ? "cover" : "contain";
                const background = BACKGROUND_CSS[backgroundWidget.value] ? backgroundWidget.value : "white";
                previewBox.style.background = BACKGROUND_CSS[background];
                placeholder.style.color = background === "black" ? "#aaa" : "#666";
                if (!paths.length) {
                    const random = mode() === "random";
                    showPlaceholder(
                        random
                            ? pool.error ? "Could not read the folder" : pool.count === 0 ? "No images in this folder" : "…"
                            : "No images chosen - tap to choose some"
                    );
                    return;
                }
                const rects = cellRects(paths.length, side, gap);
                if (!rects) {
                    showPlaceholder("Too many images for this size and gap - raise the size, lower the gap or choose fewer");
                    return;
                }
                const key = JSON.stringify([paths, side, gap, fit, background]);
                if (key === drawn) return;
                drawn = key;
                const cells = paths.map((path, index) => {
                    const rect = rects[index];
                    const cell = document.createElement("div");
                    cell.style.cssText =
                        "position:absolute;left:" + (rect.x / side) * 100 + "%;top:" + (rect.y / side) * 100 + "%;" +
                        "width:" + (rect.width / side) * 100 + "%;height:" + (rect.height / side) * 100 + "%;";
                    const img = document.createElement("img");
                    img.style.cssText = "width:100%;height:100%;object-fit:" + fit + ";display:block;";
                    img.draggable = false;
                    img.alt = "";
                    img.title = path;
                    const { subfolder, filename } = splitPath(path);
                    const pixels = (Math.max(rect.width, rect.height) / side) * MAX_PREVIEW * Math.min(window.devicePixelRatio || 1, 2);
                    img.src = thumbUrl(subfolder, filename, thumbBucket(pixels), node.__collageStamp || "");
                    img.addEventListener("error", () => {
                        img.remove();
                        cell.textContent = "⚠️";
                        cell.style.cssText += "display:flex;align-items:center;justify-content:center;font-size:18px;";
                    });
                    cell.appendChild(img);
                    return cell;
                });
                previewBox.replaceChildren(...cells);
            }

            function refresh() {
                const current = mode();
                const paths = shownPaths();
                const side = Number(sizeWidget.value) || 1024;
                if (current === "random") {
                    const where = folderWidget.value || "input folder";
                    poolChip.textContent = pool.error
                        ? "📁 " + where + " · " + pool.error
                        : "📁 " + where + " · " + (pool.count === null ? "…" : pool.count + (pool.truncated ? "+" : "")) + " images";
                    label.textContent = pool.error ? "" : "🎲 seed " + seedWidget.value + " → " + describe(paths.length, side);
                } else {
                    label.textContent = describe(paths.length, side);
                }
                choose.textContent = current === "random" ? "📁 Choose folder" : "🖼 Choose images (" + paths.length + ")";
                drawPreview();
                app.graph.setDirtyCanvas(true, true);
            }

            // random: which images the current seed picks (and how many the folder holds)
            async function refreshPool() {
                const token = ++poolToken;
                if (mode() !== "random") {
                    refresh();
                    return;
                }
                try {
                    const data = await fetchPick(folderWidget.value || "", !!subWidget.value, seedWidget.value, countValue());
                    if (token !== poolToken) return;
                    pool = { picked: data.picked, count: data.count, truncated: !!data.truncated, error: "" };
                } catch (e) {
                    if (token !== poolToken) return;
                    pool = { picked: [], count: null, truncated: false, error: e.message };
                }
                refresh();
            }
            let previewTimer = null;
            function schedulePool() {
                clearTimeout(previewTimer);
                previewTimer = setTimeout(refreshPool, 150);
            }

            function applyMode() {
                const current = mode();
                for (const [value, button] of segButtons) {
                    const on = value === current;
                    button.style.background = on ? "#1d4f86" : "#2c2c2e";
                    button.style.borderColor = on ? "#4aa3ff" : "#555";
                }
                const random = current === "random";
                show(poolRow, random, "flex");
                show(clear, !random);
                show(upload, !random);
                show(dice, random);
                subBox.checked = !!subWidget.value;
                // count and seed only matter for the random mode
                const seedControl = byName("control_after_generate");
                setWidgetHidden(countWidget, !random);
                setWidgetHidden(seedWidget, !random);
                if (seedControl) setWidgetHidden(seedControl, !random);
                node.setSize([node.size[0], Math.max(node.size[1], node.computeSize()[1])]);
            }

            // switching modes keeps what the picker is showing: the random picks become the manual list
            async function setMode(value) {
                if (value === mode()) return;
                if (value === "manual" && pool.picked.length) setList(pool.picked);
                setValue(modeWidget, value);
                if (value === "random" && !folderWidget.value) {
                    const first = listed()[0];
                    if (first) setValue(folderWidget, splitPath(first).subfolder);
                }
                applyMode();
                drawn = "";
                refreshPool();
                refresh();
            }

            function setList(paths) {
                setValue(imagesWidget, formatList(parseList(formatList(paths)).slice(0, MAX_IMAGES)));
                node.__collageStamp = String(Date.now()); // an upload may have replaced a same-named file
                refresh();
            }

            function setFolder(folder) {
                setValue(folderWidget, folder);
                refreshPool();
                refresh();
            }

            function openPicker() {
                if (mode() === "random") {
                    openImageGallery({
                        current: "",
                        folder: folderWidget.value || "",
                        title: "Choose the folder to pick from",
                        onSelect: (path) => setFolder(splitPath(path).subfolder),
                        onUseFolder: setFolder,
                    });
                    return;
                }
                const paths = listed();
                openImageGallery({
                    multiple: true,
                    selected: paths,
                    max: MAX_IMAGES,
                    folder: splitPath(paths[paths.length - 1] || "").subfolder,
                    title: "Choose images for the collage",
                    onChange: setList,
                });
            }
            // real DOM clicks, as in the other pickers: nothing here closes by itself on a phone
            choose.addEventListener("click", openPicker);
            previewBox.addEventListener("click", openPicker);
            poolChip.addEventListener("click", openPicker);

            clear.addEventListener("click", () => setList([]));
            subBox.addEventListener("change", () => {
                setValue(subWidget, subBox.checked);
                refreshPool();
            });
            dice.addEventListener("click", () => {
                setValue(seedWidget, 1 + Math.floor(Math.random() * (MAX_SEED - 1)));
                refreshPool();
            });

            async function uploadFiles(files) {
                files = files.filter(isImageFile);
                if (!files.length) {
                    label.textContent = "Not an image this node can load (png, jpg, webp, bmp, gif)";
                    return;
                }
                if (mode() !== "manual") await setMode("manual");
                const paths = listed();
                const subfolder = splitPath(paths[paths.length - 1] || "").subfolder;
                const added = [];
                try {
                    for (const file of files) added.push(await uploadToInput(file, subfolder));
                } catch (e) {
                    label.textContent = e.message;
                    return;
                }
                setList([...paths, ...added]);
            }
            upload.addEventListener("click", () => fileInput.click());
            fileInput.addEventListener("change", () => {
                uploadFiles([...fileInput.files]);
                fileInput.value = "";
            });
            previewBox.addEventListener("dragover", (e) => e.preventDefault());
            previewBox.addEventListener("drop", (e) => {
                e.preventDefault();
                uploadFiles([...e.dataTransfer.files]);
            });
            node.onDragOver = (e) =>
                !!(e.dataTransfer && e.dataTransfer.items &&
                    [...e.dataTransfer.items].some((i) => i.kind === "file" && i.type.startsWith("image/")));
            node.onDragDrop = (e) => {
                const files = [...e.dataTransfer.files].filter(isImageFile);
                if (files.length) uploadFiles(files);
                return files.length > 0;
            };

            // Everything the preview depends on, polled: the seed moves by itself after every queued run
            // (control after generate) and widgets also change from outside (a loaded workflow, the API).
            const signature = () =>
                JSON.stringify([seedWidget.value, countWidget.value, sizeWidget.value, gapWidget.value, fitWidget.value,
                    backgroundWidget.value, folderWidget.value, subWidget.value, imagesWidget.value]);
            let lastSignature = signature();
            const watch = setInterval(() => {
                const now = signature();
                if (now === lastSignature) return;
                lastSignature = now;
                if (mode() === "random") schedulePool();
                else refresh();
            }, 400);
            const onRemoved = node.onRemoved;
            node.onRemoved = function () {
                clearInterval(watch);
                clearTimeout(previewTimer);
                return onRemoved ? onRemoved.apply(this, arguments) : undefined;
            };

            // everything the saved widgets decide, drawn again (after a load)
            node.imageCollageRefresh = () => {
                lastSignature = signature();
                drawn = "";
                applyMode();
                refreshPool();
                refresh();
            };
            node.setSize([Math.max(node.size[0], 360), Math.max(node.size[1], 600)]);
            node.imageCollageRefresh();
            return result;
        };

        // a loaded workflow applies widgets_values directly, bypassing callbacks
        const onConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const result = onConfigure ? onConfigure.apply(this, arguments) : undefined;
            if (this.imageCollageRefresh) this.imageCollageRefresh();
            return result;
        };
    },
});
