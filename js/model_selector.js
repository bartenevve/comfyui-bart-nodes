import { app } from "../../scripts/app.js";
import { fetchModels, openModelPicker } from "./bart_model_picker.js";
import { MAX_MODELS, activate, addModel, moveRow, parseModels, removeAt, replaceAt, serializeModels } from "./bart_model_list_logic.js";
import { attachRowDrag } from "./bart_row_drag.js";

const NODE_NAME = "ModelSelector";
const OUTPUT_FOR = { MODEL: 0, CLIP: 1, VAE: 2, CLIP_VISION: 3 };

// hide a widget without removing it: an unknown type is not drawn, its value still serializes
function setWidgetHidden(widget, hidden) {
    if (hidden) {
        if (widget.origType === undefined) {
            widget.origType = widget.type;
            widget.origComputeSize = widget.computeSize;
        }
        widget.type = "model_selector_hidden";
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

function button(label, extra = "") {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = label;
    b.style.cssText =
        "min-height:44px;padding:0 12px;font-size:15px;border-radius:10px;border:1px solid #555;background:#2c2c2e;color:#eee;" +
        "cursor:pointer;touch-action:manipulation;-webkit-tap-highlight-color:transparent;" + extra;
    return b;
}

app.registerExtension({
    name: "comfyui.model_selector",
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_NAME) return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = onNodeCreated ? onNodeCreated.apply(this, arguments) : undefined;
            const node = this;
            const byName = (name) => (node.widgets || []).find((w) => w.name === name);
            // `model` is the ON one (what the server loads: unchanged since the node had a single model), `models`
            // the whole list; the second is saved after the other widgets, so older workflows load as a list of one
            const store = byName("model");
            const listStore = byName("models");
            if (!store || !listStore) {
                console.warn("ModelSelector: a widget was converted to an input; skipping the selector UI.");
                return result;
            }
            setWidgetHidden(store, true);
            setWidgetHidden(listStore, true);

            let state = { ids: [], active: "" };
            let known = null; // id -> what the server knows about the file; null until the first answer

            const box = document.createElement("div");
            box.style.cssText = "display:flex;flex-direction:column;gap:6px;width:100%;box-sizing:border-box;padding:2px 0;";
            const domWidget = node.addDOMWidget("model_chooser", "model_chooser", box, {
                serialize: false,
                getMinHeight: () => 8 + (state.ids.length + 1) * 50 + (state.active ? 24 : 0),
            });
            // right after the hidden store: positions are saved by index, never reorder later
            node.widgets.splice(node.widgets.indexOf(domWidget), 1);
            node.widgets.splice(node.widgets.indexOf(store) + 1, 0, domWidget);

            const infoOf = (id) => (known ? known.get(id) || null : null);

            // what the node gives is known from the ON file: the outputs it does not fill are drawn dimmed
            function markOutputs(outputs) {
                for (const [name, index] of Object.entries(OUTPUT_FOR)) {
                    const slot = (node.outputs || [])[index];
                    if (!slot) continue;
                    slot.color_off = slot.color_on = undefined;
                    const gives = !outputs || outputs.includes(name);
                    slot.label = gives ? undefined : slot.name + " (none)";
                }
            }

            // the chosen list goes into the widgets: `model` = the ON row, `models` = every row
            function commit(next) {
                state = next;
                store.value = state.active;
                listStore.value = serializeModels(state);
                if (store.callback) store.callback(store.value);
                if (listStore.callback) listStore.callback(listStore.value);
                render();
            }

            function openFor(index) {
                const id = index === null ? "" : state.ids[index];
                openModelPicker({
                    current: id, // adding: nothing is highlighted yet
                    onSelect: (chosen) => commit(index === null ? addModel(state, chosen) : replaceAt(state, index, chosen)),
                });
            }

            function makeRow(id, index) {
                const line = document.createElement("div");
                line.style.cssText = "display:flex;gap:6px;align-items:center;";
                const on = id === state.active;
                const handle = document.createElement("div");
                handle.textContent = "⋮⋮";
                handle.title = "Drag to change the order";
                handle.style.cssText = "min-width:22px;min-height:44px;display:flex;align-items:center;justify-content:center;" +
                    "cursor:grab;opacity:.55;touch-action:none;user-select:none;-webkit-user-select:none;font-size:16px;";
                attachRowDrag({
                    handle,
                    line,
                    index,
                    getLines: () => [...box.children].slice(0, state.ids.length),
                    onMove: (from, to) => commit(moveRow(state, from, to)),
                    onDone: render,
                });
                const toggle = button(on ? "ON" : "OFF", "min-width:52px;padding:0 6px;font-weight:700;");
                toggle.style.background = on ? "#1d6f3a" : "#3a3a3c";
                toggle.style.borderColor = on ? "#4ad37a" : "#555";
                toggle.title = on
                    ? "This model is the one that is loaded. Switch another one on to change it: one is always on."
                    : "Load this model instead (the one that is on goes off)";
                toggle.addEventListener("click", () => {
                    if (!on) commit(activate(state, id));
                });
                const info = infoOf(id);
                const missing = known !== null && !info;
                const shown = info ? info.name : id.split("::").slice(1).join("::") || id;
                const name = button((missing ? "⚠ " : "") + shown, "flex:1;min-width:0;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;");
                name.title = missing ? `${id}: not found in the model folders` : info ? `${info.id}\nClick to choose another model for this row` : id;
                if (missing) name.style.borderColor = "#d33";
                if (!on) name.style.opacity = "0.5";
                name.addEventListener("click", () => openFor(index));
                const remove = button("✕", "min-width:44px;padding:0;");
                remove.title = "Remove this model from the list";
                remove.addEventListener("click", () => commit(removeAt(state, index)));
                line.append(handle, toggle, name, remove);
                return line;
            }

            function render() {
                const rows = state.ids.map(makeRow);
                if (state.ids.length < MAX_MODELS) {
                    const add = button(state.ids.length ? "＋ Add a model…" : "＋ Choose a model…", "text-align:left;");
                    add.addEventListener("click", () => openFor(null));
                    const addLine = document.createElement("div");
                    addLine.style.cssText = "display:flex;";
                    add.style.flex = "1";
                    addLine.appendChild(add);
                    rows.push(addLine);
                }
                const current = infoOf(state.active);
                const line = document.createElement("div");
                line.style.cssText = "font-size:12px;opacity:.8;padding:0 4px;min-height:16px;";
                if (current) {
                    const facts = [current.kind, current.family, [current.format, current.precision, current.params_text].filter(Boolean).join(" ")];
                    line.textContent = facts.filter(Boolean).join(" · ") + (current.outputs && current.outputs.length ? "  →  " + current.outputs.join(", ") : "");
                } else if (state.active && known !== null) {
                    line.textContent = "not found in the model folders";
                }
                if (state.active) rows.push(line);
                markOutputs(current ? current.outputs : null);
                box.replaceChildren(...rows);
                node.setSize([Math.max(node.size[0], 380), Math.max(node.size[1], node.computeSize()[1])]);
                app.graph.setDirtyCanvas(true, true);
            }

            async function refreshFromServer() {
                try {
                    const data = await fetchModels(false);
                    known = new Map(data.models.map((m) => [m.id, m]));
                } catch (e) {
                    known = null;
                }
                render();
            }

            node.modelSelectorRestore = () => {
                state = parseModels(listStore.value, store.value);
                // an older workflow (or a hand edit) can leave the two widgets apart: the list wins, `model` follows
                if (store.value !== state.active) store.value = state.active;
                listStore.value = serializeModels(state);
                render();
                refreshFromServer();
            };
            node.setSize([Math.max(node.size[0], 380), node.size[1]]);
            node.modelSelectorRestore();
            return result;
        };

        // a loaded workflow applies widgets_values directly, bypassing callbacks
        const onConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const out = onConfigure ? onConfigure.apply(this, arguments) : undefined;
            if (this.modelSelectorRestore) this.modelSelectorRestore();
            return out;
        };
    },
});
