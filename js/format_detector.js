// Bart's Format Detector: the settings as buttons. The node keeps its ordinary widgets (so saved workflows, the API
// format and links from other nodes work as before); they are hidden and the panel reads and writes their values. A
// widget that gets its value through a link is shown as it is and its buttons are switched off. `megapixels` stays the
// ordinary number field (it can be typed into or linked), with buttons for the common sizes above it.
import { app } from "../../scripts/app.js";
import { AUTO, CUSTOM, PORTRAIT, LANDSCAPE, RANDOM, SIZES, FORMATS, parsePool, serializePool, togglePool } from "./bart_format_logic.js";

const NODE_NAME = "FormatDetector";
const HIDDEN = ["format", "custom_ratio", "limit_h3", "crop_image", "random_formats", "seed", "control_after_generate"];
const MAX_SEED = 0x7fffffff;
const GAP = 6;

const widgetOf = (node, name) => (node.widgets || []).find((w) => w.name === name);
const isLinked = (node, name) => (node.inputs || []).some((input) => input.name === name && input.link != null);

// hide a widget without removing it: an unknown type is not drawn, its value still serializes
function setHidden(widget, hidden) {
    if (hidden) {
        if (widget.origType === undefined) {
            widget.origType = widget.type;
            widget.origComputeSize = widget.computeSize;
        }
        widget.type = "format_detector_hidden";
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

function button(label, { on = false, disabled = false, title = "", onClick } = {}) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = label;
    b.title = title;
    b.disabled = disabled;
    b.style.cssText =
        "min-width:0;height:36px;padding:0 4px;font-size:13px;border-radius:8px;border:1px solid #555;background:#2c2c2e;" +
        "color:#eee;cursor:pointer;touch-action:manipulation;-webkit-tap-highlight-color:transparent;white-space:nowrap;" +
        "overflow:hidden;text-overflow:ellipsis;";
    if (on) {
        b.style.background = "#1d6f3a";
        b.style.borderColor = "#4ad37a";
        b.style.fontWeight = "700";
    }
    if (disabled) {
        b.style.opacity = "0.4";
        b.style.cursor = "default";
    }
    if (onClick) b.addEventListener("click", onClick);
    return b;
}

function grid(columns, children) {
    const row = document.createElement("div");
    row.style.cssText = `display:grid;grid-template-columns:repeat(${columns},minmax(0,1fr));gap:4px;`;
    row.append(...children);
    return row;
}

function setup(node) {
    if (!widgetOf(node, "format") || !widgetOf(node, "seed")) return;
    const box = document.createElement("div");
    box.style.cssText = `display:flex;flex-direction:column;gap:${GAP}px;width:100%;box-sizing:border-box;`;
    let height = 200;

    const value = (name) => (widgetOf(node, name) || {}).value;
    const set = (name, next) => {
        const widget = widgetOf(node, name);
        if (!widget) return;
        widget.value = next;
        if (widget.callback) widget.callback(next);
    };
    // the seed moves by itself only while it decides something: otherwise every run would redo what follows the node
    const setControl = (mode) => {
        const control = widgetOf(node, "control_after_generate");
        if (control) control.value = mode;
    };

    function chooseFormat(format) {
        const before = value("format");
        set("format", format);
        if (format !== RANDOM) setControl("fixed");
        else if (before !== RANDOM) setControl("randomize");
        render();
    }

    function render() {
        for (const name of HIDDEN) {
            const widget = widgetOf(node, name);
            if (widget) setHidden(widget, !isLinked(node, name));
        }
        const format = value("format");
        const formatLinked = isLinked(node, "format");
        const random = format === RANDOM && !formatLinked;
        const pool = parsePool(value("random_formats"));
        const rows = []; // [element, height]
        const add = (element, size = 36) => rows.push([element, size]);

        const mode = (name, label, title) =>
            button(label, { on: !formatLinked && format === name, disabled: formatLinked, title, onClick: () => chooseFormat(name) });
        const cell = (name) => {
            const chosen = random ? pool.includes(name) : !formatLinked && format === name;
            return button(name, {
                on: chosen,
                disabled: formatLinked,
                title: random ? (chosen ? `${name}: in the draw` : `${name}: left out`) : `Use ${name}`,
                onClick: () => {
                    if (!random) return chooseFormat(name);
                    set("random_formats", serializePool(togglePool(pool, name)));
                    render();
                },
            });
        };
        add(grid(4, [
            mode(AUTO, "Auto", "The format nearest to the proportions of the image (16:9 without an image)"),
            mode(RANDOM, "🎲 Random", "One of the formats you switch on below, picked by the seed"),
            mode(CUSTOM, "Custom", "Your own ratio, such as 16:10 or 1.85"),
            cell("1:1"),
        ]));
        add(grid(6, LANDSCAPE.map(cell)));
        add(grid(6, PORTRAIT.map(cell)));

        if (random) {
            const fill = (label, names) =>
                button(label, {
                    title: "Switch on these formats, and only these",
                    onClick: () => {
                        set("random_formats", serializePool(names));
                        render();
                    },
                });
            add(grid(3, [fill("All", FORMATS), fill("Landscape", LANDSCAPE), fill("Portrait", PORTRAIT)]));
            const control = widgetOf(node, "control_after_generate");
            const fresh = !!control && control.value !== "fixed";
            const seedLinked = isLinked(node, "seed");
            add(grid(2, [
                button(fresh ? "🔁 New pick each run" : "📌 Same pick each run", {
                    on: fresh,
                    disabled: seedLinked,
                    title: "Whether the seed changes after every queued run",
                    onClick: () => {
                        setControl(fresh ? "fixed" : "randomize");
                        render();
                    },
                }),
                button("🎲 New seed", {
                    disabled: seedLinked,
                    title: `Seed now: ${value("seed")}`,
                    onClick: () => {
                        set("seed", Math.floor(Math.random() * MAX_SEED));
                        render();
                    },
                }),
            ]));
        }

        if (format === CUSTOM && !formatLinked && !isLinked(node, "custom_ratio")) {
            const input = document.createElement("input");
            input.value = value("custom_ratio") || "";
            input.placeholder = "width:height, such as 16:10 or 1.85";
            input.title = "Custom ratio";
            input.style.cssText = "height:36px;box-sizing:border-box;border-radius:8px;border:1px solid #555;background:#1c1c1e;color:#eee;padding:0 10px;font-size:13px;";
            input.addEventListener("input", () => set("custom_ratio", input.value));
            input.addEventListener("keydown", (event) => event.stopPropagation()); // typing must not trigger canvas shortcuts
            add(input);
        }

        const toggle = (name, label, title) => {
            const on = !!value(name);
            return button(`${label}: ${on ? "ON" : "OFF"}`, {
                on,
                disabled: isLinked(node, name),
                title,
                onClick: () => {
                    set(name, !on);
                    render();
                },
            });
        };
        add(grid(2, [
            toggle("crop_image", "Crop image", "On: the image is cut to the format and scaled to width x height. Off: it goes out unchanged."),
            toggle("limit_h3", "H3 limit", "Keep the frame within MiniMax H3's canvas of 768 x 1344 pixels (1.03 MP)"),
        ]));

        if (node.formatDetectorInfo) {
            const info = document.createElement("div");
            info.textContent = "Last run: " + node.formatDetectorInfo;
            info.title = node.formatDetectorInfo;
            info.style.cssText = "height:32px;overflow:hidden;font-size:12px;line-height:16px;opacity:.8;word-break:break-word;";
            add(info, 32);
        }

        const sizesLinked = isLinked(node, "megapixels");
        add(grid(SIZES.length, SIZES.map(([size, label]) =>
            button(label, {
                on: !sizesLinked && Math.abs(Number(value("megapixels")) - size) < 0.001,
                disabled: sizesLinked,
                title: `${size} megapixels`,
                onClick: () => {
                    set("megapixels", size);
                    render();
                },
            })
        )));

        box.replaceChildren(...rows.map(([element]) => element));
        height = rows.reduce((sum, [, size]) => sum + size + GAP, 0) + 12;
        node.setSize([Math.max(node.size[0], 400), node.computeSize()[1]]);
        app.graph.setDirtyCanvas(true, true);
    }

    const panel = node.addDOMWidget("format_panel", "format_detector_panel", box, { serialize: false, getValue: () => "", setValue: () => {} });
    panel.serialize = false;
    panel.options.getMinHeight = () => height;
    panel.options.getMaxHeight = () => height;
    node.widgets.splice(node.widgets.indexOf(panel), 1);
    node.widgets.unshift(panel);

    // a number typed into the field moves the highlight of the size buttons
    const megapixels = widgetOf(node, "megapixels");
    if (megapixels) {
        const original = megapixels.callback;
        let inside = false;
        megapixels.callback = function () {
            const out = original ? original.apply(this, arguments) : undefined;
            if (!inside) {
                inside = true;
                queueMicrotask(() => {
                    render();
                    inside = false;
                });
            }
            return out;
        };
    }

    node.formatDetectorRender = render;
    node.formatDetectorSetControl = setControl;
    setControl("fixed");
    render();
}

app.registerExtension({
    name: "comfyui.bart_format_detector",
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_NAME) return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = onNodeCreated ? onNodeCreated.apply(this, arguments) : undefined;
            setup(this);
            return result;
        };

        // the saved values arrive after the node is created
        const onConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const result = onConfigure ? onConfigure.apply(this, arguments) : undefined;
            const widget = widgetOf(this, "format");
            if (widget && widget.value !== RANDOM && this.formatDetectorSetControl) this.formatDetectorSetControl("fixed");
            if (this.formatDetectorRender) this.formatDetectorRender();
            return result;
        };

        const onConnectionsChange = nodeType.prototype.onConnectionsChange;
        nodeType.prototype.onConnectionsChange = function () {
            const result = onConnectionsChange ? onConnectionsChange.apply(this, arguments) : undefined;
            // the link is noted on the input only after this call
            queueMicrotask(() => this.formatDetectorRender && this.formatDetectorRender());
            return result;
        };

        const onExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (message) {
            if (onExecuted) onExecuted.apply(this, arguments);
            if (!message || !message.format_info) return;
            this.formatDetectorInfo = String(message.format_info[0] || "");
            if (this.formatDetectorRender) this.formatDetectorRender();
        };
    },
});
