import { app } from "../../scripts/app.js";
import { clamp, createCropOverlay, fitBox, placeBox, ratioOf, snapPair } from "./bart_crop_editor.js";
import { fetchListing, joinPath, openImageGallery, sortFiles, splitPath } from "./bart_image_gallery.js";

const NODE_NAME = "SmartLoadImage";
const IMAGE_EXTENSIONS = /\.(png|jpe?g|webp|bmp|gif)$/i;
// Only what the node can actually load: the server lists, thumbnails and decodes these extensions.
// (A HEIC / AVIF / SVG file would upload fine, then be unselectable.) The extension decides, not
// File.type, which the OS fills in unreliably (older Windows + .webp).
const ACCEPT = ".png,.jpg,.jpeg,.webp,.bmp,.gif";
function isImageFile(file) {
    return IMAGE_EXTENSIONS.test(file.name);
}

// hide a widget without removing it: an unknown type is not drawn, its value still serializes
function hideWidget(widget) {
    widget.type = "smart_load_image_hidden";
    widget.computeSize = () => [0, -4];
    const el = widget.element || widget.inputEl;
    if (el && el.style) el.style.display = "none";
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

app.registerExtension({
    name: "comfyui.smart_load_image",
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_NAME) return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = onNodeCreated ? onNodeCreated.apply(this, arguments) : undefined;
            const node = this;
            const byName = (name) => (node.widgets || []).find((w) => w.name === name);

            const imageWidget = byName("image");
            const cropWidgets = {
                x: byName("crop_x"), y: byName("crop_y"), w: byName("crop_width"), h: byName("crop_height"),
            };
            const lockWidget = byName("aspect_lock");
            const snapWidget = byName("snap_to");
            if (!imageWidget || !lockWidget || !snapWidget || Object.values(cropWidgets).some((w) => !w)) {
                console.warn("SmartLoadImage: a widget was converted to an input; skipping the crop editor.");
                return result;
            }

            // ---- DOM: image + crop overlay ------------------------------------
            const stage = document.createElement("div");
            stage.style.cssText =
                "position:relative;width:100%;height:100%;min-height:200px;display:flex;" +
                "align-items:center;justify-content:center;overflow:hidden;user-select:none;touch-action:none;";
            const img = document.createElement("img");
            img.style.cssText = "display:block;max-width:100%;max-height:100%;object-fit:contain;";
            img.draggable = false;
            stage.appendChild(img);

            const infoEl = document.createElement("div");
            infoEl.style.cssText = "font-size:11px;opacity:0.75;text-align:center;padding:2px 4px;";

            let natW = 0;
            let natH = 0;

            // ---- state <-> widgets --------------------------------------------
            const snap = () => parseInt(snapWidget.value, 10) || 1;
            const full = () => ({ x: 0, y: 0, w: natW, h: natH });

            // zero width/height = "no crop"; anything else is clamped into the image
            function getBox() {
                const w = Number(cropWidgets.w.value) || 0;
                const h = Number(cropWidgets.h.value) || 0;
                if (!natW || w <= 0 || h <= 0) return full();
                const x = clamp(Math.round(Number(cropWidgets.x.value) || 0), 0, natW - 1);
                const y = clamp(Math.round(Number(cropWidgets.y.value) || 0), 0, natH - 1);
                return { x, y, w: Math.min(w, natW - x), h: Math.min(h, natH - y) };
            }

            function setBox(box) {
                const isFull = box.x === 0 && box.y === 0 && box.w >= natW && box.h >= natH;
                cropWidgets.x.value = isFull ? 0 : box.x;
                cropWidgets.y.value = isFull ? 0 : box.y;
                cropWidgets.w.value = isFull ? 0 : box.w;
                cropWidgets.h.value = isFull ? 0 : box.h;
                render();
            }

            let serverSize = "";
            function render() {
                cropOverlay.update();
                if (!natW) {
                    infoEl.textContent = "";
                    return;
                }
                const box = getBox();
                const cropped = box.w < natW || box.h < natH;
                const ratio = (box.w / box.h).toFixed(3);
                infoEl.textContent =
                    `${natW}×${natH}` +
                    (cropped ? ` → ${box.w}×${box.h} at (${box.x}, ${box.y}) · ${ratio}` : " · no crop") +
                    (serverSize ? ` · last run: ${serverSize}` : "");
                app.graph.setDirtyCanvas(true, true);
            }

            // ---- pointer interaction ------------------------------------------
            const cropOverlay = createCropOverlay({
                stage,
                img,
                nat: () => ({ w: natW, h: natH }),
                getBox: () => getBox(),
                setBox: (box) => setBox(box),
                ratio: () => ratioOf(lockWidget.value, natW, natH),
                snap: () => snap(),
            });

            // ---- image selection, upload, preview -----------------------------
            function previewUrl(name) {
                const slash = name.lastIndexOf("/");
                const params = new URLSearchParams({
                    filename: slash >= 0 ? name.slice(slash + 1) : name,
                    type: "input",
                    subfolder: slash >= 0 ? name.slice(0, slash) : "",
                    t: String(Date.now()),
                });
                return "/view?" + params.toString();
            }

            function loadPreview() {
                natW = 0;
                natH = 0;
                if (!imageWidget.value) {
                    img.removeAttribute("src");
                    render();
                    return;
                }
                img.src = previewUrl(imageWidget.value);
            }
            img.addEventListener("load", () => {
                natW = img.naturalWidth;
                natH = img.naturalHeight;
                render();
            });
            img.addEventListener("error", () => {
                natW = 0;
                natH = 0;
                render();
                infoEl.textContent = "could not load " + imageWidget.value;
            });
            if (typeof ResizeObserver !== "undefined") {
                new ResizeObserver(() => render()).observe(stage);
            }

            function resetCrop() {
                cropWidgets.x.value = 0;
                cropWidgets.y.value = 0;
                cropWidgets.w.value = 0;
                cropWidgets.h.value = 0;
                serverSize = "";
            }

            const origImageCallback = imageWidget.callback;
            imageWidget.callback = function () {
                const value = origImageCallback ? origImageCallback.apply(this, arguments) : undefined;
                resetCrop();
                loadPreview();
                showName();
                return value;
            };

            // The file is chosen on the picker screen (the same gallery as Image Picker: subfolders, search,
            // sorting), so the string widget itself stays out of sight.
            hideWidget(imageWidget);
            const nameEl = document.createElement("div");
            nameEl.style.cssText = "font-size:12px;opacity:.8;text-align:center;word-break:break-all;min-height:16px;";
            function showName() {
                nameEl.textContent = imageWidget.value || "No image selected";
            }
            function setImage(path, force = false) {
                if (path === imageWidget.value && !force) return; // the same file keeps its crop
                imageWidget.value = path;
                if (imageWidget.callback) imageWidget.callback(path); // resets the crop (a new file) and loads the preview
                showName();
            }
            function openPicker() {
                openImageGallery({
                    current: imageWidget.value || "",
                    title: "Choose an image",
                    onSelect: setImage,
                });
            }
            // ◀ / ▶: the neighbour in the same folder, in the order the gallery's sort menu last had;
            // taps queue up so a second one starts from where the first ended
            let stepping = Promise.resolve();
            function step(direction) {
                stepping = stepping.then(async () => {
                    try {
                        const { subfolder } = splitPath(imageWidget.value || "");
                        const paths = sortFiles((await fetchListing(subfolder)).files).map((file) => joinPath(subfolder, file.name));
                        if (!paths.length) return;
                        const index = paths.indexOf(imageWidget.value || "");
                        setImage(paths[index < 0 ? 0 : (index + direction + paths.length) % paths.length]);
                    } catch (e) {
                        infoEl.textContent = "could not list the folder: " + e.message;
                    }
                });
            }

            async function uploadFile(file) {
                try {
                    const body = new FormData();
                    body.append("image", file);
                    const resp = await fetch("/upload/image", { method: "POST", body });
                    if (resp.status !== 200) {
                        console.error("smart_load_image upload failed:", resp.status, resp.statusText);
                        infoEl.textContent = "upload failed: HTTP " + resp.status + (resp.status === 413 ? " (file too large for the server or proxy)" : "");
                        return;
                    }
                    const data = await resp.json();
                    const name = data.subfolder ? data.subfolder + "/" + data.name : data.name;
                    setImage(name, true); // an upload may have replaced a file of the same name
                } catch (e) {
                    console.error("smart_load_image upload failed:", e);
                    infoEl.textContent = "upload failed (network error)";
                }
            }

            const fileInput = document.createElement("input");
            fileInput.type = "file";
            fileInput.accept = ACCEPT;
            fileInput.style.display = "none";
            fileInput.addEventListener("change", () => {
                const usable = [...fileInput.files].filter(isImageFile);
                if (!usable.length && fileInput.files.length) infoEl.textContent = "not an image this node can load (png, jpg, webp, bmp, gif)";
                for (const file of usable) uploadFile(file);
                fileInput.value = "";
            });
            document.body.appendChild(fileInput);
            const onRemoved = node.onRemoved;
            node.onRemoved = function () {
                fileInput.remove();
                return onRemoved ? onRemoved.apply(this, arguments) : undefined;
            };

            // dropping on the DOM stage lands on the stage, not on the canvas node
            stage.addEventListener("dragover", (e) => {
                e.preventDefault();
                stage.style.outline = "2px dashed #5af";
            });
            stage.addEventListener("dragleave", () => { stage.style.outline = ""; });
            stage.addEventListener("drop", (e) => {
                e.preventDefault();
                stage.style.outline = "";
                for (const file of e.dataTransfer.files) if (isImageFile(file)) uploadFile(file);
            });
            node.onDragOver = (e) =>
                !!(e.dataTransfer && e.dataTransfer.items &&
                    [...e.dataTransfer.items].some((i) => i.kind === "file" && i.type.startsWith("image/")));
            node.onDragDrop = (e) => {
                let handled = false;
                for (const file of e.dataTransfer.files) {
                    if (isImageFile(file)) { uploadFile(file); handled = true; }
                }
                return handled;
            };

            // ---- widgets: numbers, aspect lock, buttons -----------------------
            for (const widget of Object.values(cropWidgets)) {
                const original = widget.callback;
                widget.callback = function () {
                    const value = original ? original.apply(this, arguments) : undefined;
                    render();
                    return value;
                };
            }

            // picking a lock reshapes the current box around its centre (shrinking, never growing)
            function applyLock() {
                if (!natW) return;
                const ratio = ratioOf(lockWidget.value, natW, natH);
                if (!ratio) return;
                const box = getBox();
                const center = { x: box.x + box.w / 2, y: box.y + box.h / 2 };
                let w = box.w;
                let h = w / ratio;
                if (h > box.h) {
                    h = box.h;
                    w = h * ratio;
                }
                // on a grid the pair is chosen like "Fit aspect" does, not by flooring each side alone
                // (3:2 on a 64 grid would otherwise turn 640x427 into 640x384, 11% off the ratio)
                if (snap() > 1) ({ w, h } = snapPair(ratio, snap(), box.w, box.h, w));
                setBox(placeBox(center, w, h, full(), snap()));
            }
            const origLockCallback = lockWidget.callback;
            lockWidget.callback = function () {
                const value = origLockCallback ? origLockCallback.apply(this, arguments) : undefined;
                applyLock();
                return value;
            };

            const chooser = document.createElement("div");
            chooser.style.cssText = "display:flex;flex-direction:column;gap:4px;width:100%;box-sizing:border-box;";
            const chooserRow = document.createElement("div");
            chooserRow.style.cssText = "display:flex;gap:6px;";
            const prevButton = makeButton("◀");
            const chooseButton = makeButton("🖼 Choose image");
            chooseButton.style.flex = "1";
            const nextButton = makeButton("▶");
            const uploadButton = makeButton("＋");
            uploadButton.title = "Upload an image";
            chooserRow.append(prevButton, chooseButton, nextButton, uploadButton);
            chooser.append(nameEl, chooserRow);
            prevButton.addEventListener("click", () => step(-1));
            nextButton.addEventListener("click", () => step(1));
            chooseButton.addEventListener("click", openPicker);
            uploadButton.addEventListener("click", () => fileInput.click());
            showName();
            const domWidget = node.addDOMWidget("smart_load_image_stage", "stage", stage, {
                serialize: false,
                getMinHeight: () => 220,
            });
            node.addWidget("button", "⤢ Full image", null, () => {
                if (natW) setBox(full());
            });
            node.addWidget("button", "▣ Fit aspect (largest, centred)", null, () => {
                if (!natW) return;
                const ratio = ratioOf(lockWidget.value, natW, natH);
                if (!ratio) {
                    infoEl.textContent = "pick an aspect_lock first (it is 'free')";
                    return;
                }
                setBox(fitBox(full(), { x: natW / 2, y: natH / 2 }, ratio, snap()));
            });
            node.addDOMWidget("smart_load_image_info", "info", infoEl, { serialize: false, getMinHeight: () => 18 });

            // The chooser row goes in the slot right after the file widget, where the upload button used to be:
            // widgets_values are positional, so every saved workflow keeps loading. It is saved as an empty value
            // there, like the other DOM widgets.
            const chooserWidget = node.addDOMWidget("smart_load_image_chooser", "chooser", chooser, {
                serialize: false,
                getMinHeight: () => 72,
            });
            node.widgets.splice(node.widgets.indexOf(chooserWidget), 1);
            node.widgets.splice(node.widgets.indexOf(imageWidget) + 1, 0, chooserWidget);

            node.smartLoadRefresh = () => {
                showName();
                loadPreview();
            };
            node.smartLoadSetServerSize = (text) => {
                serverSize = text || "";
                render();
            };
            node.smartLoadStage = domWidget;

            node.setSize([Math.max(node.size[0], 380), Math.max(node.size[1], 640)]);
            loadPreview();
            return result;
        };

        const onExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (message) {
            if (onExecuted) onExecuted.apply(this, arguments);
            if (message && message.size && this.smartLoadSetServerSize) {
                this.smartLoadSetServerSize(message.size[0]);
            }
        };

        // a loaded workflow applies widgets_values directly, bypassing callbacks
        const onConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const result = onConfigure ? onConfigure.apply(this, arguments) : undefined;
            if (this.smartLoadRefresh) this.smartLoadRefresh();
            return result;
        };
    },
});
