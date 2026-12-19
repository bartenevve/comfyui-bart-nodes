import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { openOllamaPicker } from "./bart_ollama_picker.js";
import { openHostPicker, pingHost } from "./bart_ollama_hosts.js";
import { STATUS, addHost, firstOn, hostKey, moveRow, parseHosts, removeAt, replaceAt, serializeHosts, toggleHost } from "./bart_host_list_logic.js";
import { attachRowDrag } from "./bart_row_drag.js";

const NODE_NAME = "BartEasyOllama";
const BUTTON_LABEL = "✨ Generate answer now";
const PREVIEW_ID = "__easy_ollama_generate_preview";

const widgetOf = (node, name) => (node.widgets || []).find((w) => w.name === name);

// hide a widget without removing it: an unknown type is not drawn, its value still serializes
function hideWidget(widget) {
    widget.type = "easy_ollama_hidden";
    widget.computeSize = () => [0, -4];
    const el = widget.element || widget.inputEl;
    if (el && el.style) el.style.display = "none";
    widget.hidden = true;
}

function rowButton(label, extra = "") {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = label;
    b.style.cssText =
        "min-height:44px;padding:0 10px;font-size:15px;border-radius:10px;border:1px solid #555;background:#2c2c2e;color:#eee;" +
        "cursor:pointer;touch-action:manipulation;-webkit-tap-highlight-color:transparent;" + extra;
    return b;
}

// The servers: a list of rows like the Model Selector's (ON / OFF, drag to reorder, ✕) that takes the place of the
// `address` text widget - same name, same position, so every saved workflow keeps loading. The widget's value is the first
// row that is ON (what the node used to hold, and what the model picker and the thinking test ask); the whole list, in the
// order it is asked in, is kept in the hidden `addresses` widget.
function setupHosts(node, addressWidget, listStore) {
    hideWidget(listStore);
    let legacy = String(addressWidget.value || "");
    let rows = parseHosts(listStore.value, legacy);
    const states = new Map(); // host key -> the last /easy_ollama/ping answer
    let token = 0;

    const box = document.createElement("div");
    box.style.cssText = "display:flex;flex-direction:column;gap:6px;width:100%;box-sizing:border-box;padding:2px 0;";
    const position = node.widgets.indexOf(addressWidget);
    const dom = node.addDOMWidget("address", "easy_ollama_hosts", box, {
        getValue: () => firstOn(rows),
        setValue: (value) => {
            legacy = String(value || "");
        },
        getMinHeight: () => 8 + (rows.length + 1) * 50 + (rows.filter((row) => row.enabled).length > 1 ? 40 : 0),
    });
    node.widgets.splice(node.widgets.indexOf(dom), 1);
    node.widgets.splice(position, 1, dom);

    const model = () => String((widgetOf(node, "model") || {}).value || "");

    async function checkAll(force = false) {
        const mine = ++token;
        for (const row of rows) states.set(hostKey(row.address), null);
        render();
        await Promise.all(
            rows.map(async (row) => {
                const result = await pingHost(row.address, model(), force);
                if (mine !== token) return;
                states.set(hostKey(row.address), result);
                render();
            })
        );
    }

    function commit(next) {
        rows = next;
        listStore.value = serializeHosts(rows);
        if (listStore.callback) listStore.callback(listStore.value);
        if (addressWidget.callback) addressWidget.callback(firstOn(rows));
        checkAll();
    }

    const others = () =>
        (app.graph._nodes || [])
            .filter((other) => other !== node && other.type === NODE_NAME)
            .flatMap((other) => parseHosts((widgetOf(other, "addresses") || {}).value, "").map((row) => row.address));

    function openFor(index) {
        openHostPicker({
            current: index === null ? "" : rows[index].address,
            known: others(),
            taken: rows.map((row) => row.address),
            model: model(),
            onSelect: (address) => commit(index === null ? addHost(rows, address) : replaceAt(rows, index, address)),
        });
    }

    function makeRow(row, index) {
        const line = document.createElement("div");
        line.style.cssText = "display:flex;gap:6px;align-items:center;";
        const handle = document.createElement("div");
        handle.textContent = "⋮⋮";
        handle.title = "Drag to change the order the servers are asked in";
        handle.style.cssText = "min-width:22px;min-height:44px;display:flex;align-items:center;justify-content:center;" +
            "cursor:grab;opacity:.55;touch-action:none;user-select:none;-webkit-user-select:none;font-size:16px;";
        attachRowDrag({
            handle,
            line,
            index,
            getLines: () => [...box.children].slice(0, rows.length),
            onMove: (from, to) => commit(moveRow(rows, from, to)),
            onDone: render,
        });
        const toggle = rowButton(row.enabled ? "ON" : "OFF", "min-width:52px;padding:0 6px;font-weight:700;");
        toggle.style.background = row.enabled ? "#1d6f3a" : "#3a3a3c";
        toggle.style.borderColor = row.enabled ? "#4ad37a" : "#555";
        toggle.title = row.enabled
            ? "This server is asked. Switch it off to leave it out (one server always stays on)."
            : "Switch this server on";
        toggle.addEventListener("click", () => commit(toggleHost(rows, index)));
        const result = states.get(hostKey(row.address));
        const [color, text] = STATUS[result ? result.state : "checking"] || STATUS.unknown;
        const name = rowButton("", "flex:1;min-width:0;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;");
        const dot = document.createElement("span");
        dot.textContent = "● ";
        dot.style.color = color;
        name.append(dot, row.address);
        name.title = `${row.address}\n${text}${result && result.detail ? " - " + result.detail : ""}\nClick to change the address; the dot is checked again after any change`;
        if (!row.enabled) name.style.opacity = "0.5";
        name.addEventListener("click", () => openFor(index));
        const remove = rowButton("✕", "min-width:44px;padding:0;");
        remove.title = rows.length > 1 ? "Remove this server from the list" : "The node needs at least one server";
        if (rows.length <= 1) remove.disabled = true;
        remove.addEventListener("click", () => commit(removeAt(rows, index)));
        line.append(handle, toggle, name, remove);
        return line;
    }

    function render() {
        const lines = rows.map(makeRow);
        const add = rowButton("＋ Add a server…", "flex:1;text-align:left;");
        add.addEventListener("click", () => openFor(null));
        const addLine = document.createElement("div");
        addLine.style.cssText = "display:flex;";
        addLine.appendChild(add);
        lines.push(addLine);
        const on = rows.filter((row) => row.enabled).length;
        if (on > 1) {
            const hint = document.createElement("div");
            hint.style.cssText = "font-size:12px;opacity:.7;padding:0 4px;";
            hint.textContent = `${on} servers, asked from the top; the next one when a server is down, busy or lacks the model`;
            lines.push(hint);
        }
        box.replaceChildren(...lines);
        node.setSize([Math.max(node.size[0], 360), Math.max(node.size[1], node.computeSize()[1])]);
        app.graph.setDirtyCanvas(true, true);
    }

    // the model decides which servers have it: look again when it changes
    const modelWidget = widgetOf(node, "model");
    if (modelWidget) {
        const original = modelWidget.callback;
        let timer = null;
        modelWidget.callback = function () {
            const out = original ? original.apply(this, arguments) : undefined;
            clearTimeout(timer);
            timer = setTimeout(() => checkAll(), 600);
            return out;
        };
    }

    node.easyOllamaHostsRestore = () => {
        // a workflow from before the list holds just the address; the list, when there is one, wins
        rows = parseHosts(listStore.value, legacy);
        if (!listStore.value || listStore.value === "[]" || typeof listStore.value !== "string") listStore.value = serializeHosts(rows);
        checkAll();
    };
    node.easyOllamaHostsRestore();
}

// the prompt (API format) reduced to one node and everything it needs, ended by a Preview Any so ComfyUI has an output to run
function subPrompt(output, id) {
    const keep = {};
    const stack = [String(id)];
    while (stack.length) {
        const key = stack.pop();
        if (keep[key] || !output[key]) continue;
        keep[key] = output[key];
        for (const value of Object.values(output[key].inputs || {})) {
            if (Array.isArray(value) && value.length === 2 && typeof value[0] !== "object") stack.push(String(value[0]));
        }
    }
    if (!keep[String(id)]) return null;
    keep[PREVIEW_ID] = { class_type: "PreviewAny", inputs: { source: [String(id), 0] } };
    return keep;
}

// Watches how runs end, from BEFORE a prompt is queued: with a fast (or cached) answer the run can be over before
// api.queuePrompt() has even returned, and listening only afterwards would miss the event and wait for ever.
// wait(promptId) resolves when that prompt has ended (the node's onExecuted has filled the box by then) and rejects
// when it failed; stop() must always be called. The server's history is asked as well, as a safety net.
function watchRuns() {
    const names = ["execution_success", "execution_error", "execution_interrupted"];
    const ended = new Map(); // prompt_id -> the event that ended it
    const waiting = new Map(); // prompt_id -> { resolve, reject }
    const verdict = (type, detail) =>
        type === "execution_success" ? null : new Error((detail || {}).exception_message || "failed, see the message");
    const settle = (promptId, error) => {
        const waiter = waiting.get(promptId);
        if (!waiter) return;
        waiting.delete(promptId);
        if (error) waiter.reject(error);
        else waiter.resolve();
    };
    const listener = (event) => {
        const detail = event.detail || {};
        if (!detail.prompt_id) return;
        ended.set(detail.prompt_id, { type: event.type, detail });
        settle(detail.prompt_id, verdict(event.type, detail));
    };
    for (const name of names) api.addEventListener(name, listener);
    let timer = null;
    let poll = null;
    return {
        wait(promptId) {
            return new Promise((resolve, reject) => {
                const done = ended.get(promptId);
                if (done) return done.type === "execution_success" ? resolve() : reject(verdict(done.type, done.detail));
                waiting.set(promptId, { resolve, reject });
                timer = setTimeout(() => settle(promptId, new Error("no answer in time")), 30 * 60 * 1000);
                poll = setInterval(async () => {
                    try {
                        const resp = await fetch("/history/" + encodeURIComponent(promptId));
                        const entry = (await resp.json())[promptId];
                        const status = entry && entry.status;
                        if (status && status.completed) settle(promptId, null);
                        else if (status && status.status_str === "error") settle(promptId, new Error("failed, see the message"));
                    } catch (e) {
                        /* the events are still coming */
                    }
                }, 3000);
            });
        },
        stop() {
            clearTimeout(timer);
            clearInterval(poll);
            for (const name of names) api.removeEventListener(name, listener);
        },
    };
}

app.registerExtension({
    name: "comfyui.bart_easy_ollama",
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_NAME) return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = onNodeCreated ? onNodeCreated.apply(this, arguments) : undefined;
            const node = this;
            if (!widgetOf(node, "answer")) return result;
            const addressWidget = widgetOf(node, "address");
            const listStore = widgetOf(node, "addresses");
            if (addressWidget && listStore) setupHosts(node, addressWidget, listStore);

            let busy = false;
            const button = node.addWidget("button", BUTTON_LABEL, null, async () => {
                if (busy) return;
                busy = true;
                const label = (text) => {
                    button.name = text;
                    app.graph.setDirtyCanvas(true, true);
                };
                label("⏳ Generating…");
                node.easyOllamaProblem = "";
                const runs = watchRuns(); // before queueing: the run may end before queuePrompt returns
                try {
                    // Runs only this node and what feeds it, with an empty answer so that it asks Ollama even though
                    // the box is filled; its executed message (below) then replaces the box. The graph is not run.
                    const { output, workflow } = await app.graphToPrompt();
                    const sub = subPrompt(output, node.id);
                    if (!sub) throw new Error("this node is muted, bypassed or not in the graph");
                    sub[String(node.id)].inputs.answer = "";
                    sub[String(node.id)].inputs.use_answer = true; // the button always makes a new answer, whatever the switch says
                    const queued = await api.queuePrompt(0, { output: sub, workflow });
                    if (!queued || !queued.prompt_id) throw new Error("the server did not accept the run");
                    await runs.wait(queued.prompt_id);
                    // the run itself went through, but Ollama gave nothing (not reachable, an HTTP error, an empty answer)
                    label(node.easyOllamaProblem ? "⚠ " + node.easyOllamaProblem.slice(0, 60) : BUTTON_LABEL);
                } catch (error) {
                    label("⚠ " + String((error && error.message) || error).slice(0, 60));
                } finally {
                    runs.stop();
                    busy = false;
                }
            });
            // empties the box: the next run asks Ollama again
            node.addWidget("button", "🗑 Clear answer", null, () => {
                const answerWidget = widgetOf(node, "answer");
                if (!answerWidget) return;
                answerWidget.value = "";
                app.graph.setDirtyCanvas(true, true);
            });
            // the model list of the server the node points at, on a screen of its own (the model field stays editable)
            node.addWidget("button", "📋 Choose model…", null, () => {
                const modelWidget = widgetOf(node, "model");
                const addressWidget = widgetOf(node, "address");
                if (!modelWidget || !addressWidget) return;
                openOllamaPicker({
                    address: addressWidget.value || "",
                    current: modelWidget.value || "",
                    onSelect: (name) => {
                        modelWidget.value = name;
                        if (modelWidget.callback) modelWidget.callback(name);
                        app.graph.setDirtyCanvas(true, true);
                    },
                });
            });

            // asks the chosen model, with the chosen think value, whether it works
            const status = document.createElement("div");
            status.style.cssText = "font-size:12px;line-height:1.35;padding:2px 6px;word-break:break-word;opacity:.9;";
            status.textContent = "Pick a think value and press 🧪 to check it with the chosen model.";
            let testing = false;
            const testButton = node.addWidget("button", "🧪 Test thinking", null, async () => {
                if (testing) return;
                const get = (name) => (widgetOf(node, name) || {}).value;
                testing = true;
                testButton.name = "⏳ Testing…";
                status.style.color = "";
                status.textContent = `Asking ${get("model") || "?"} with think = ${get("think") || "default"}…`;
                app.graph.setDirtyCanvas(true, true);
                try {
                    const resp = await fetch("/easy_ollama/check_think", {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ address: get("address") || "", model: get("model") || "", think: get("think") || "default", settings: get("settings") || "" }),
                    });
                    const data = await resp.json().catch(() => ({}));
                    if (!resp.ok || data.error) throw new Error(data.error || "HTTP " + resp.status);
                    const icon = { works: "✅", no_thinking: "➖", unsupported: "❌", rejected: "❌", error: "⚠" }[data.verdict] || "•";
                    status.style.color = data.verdict === "works" ? "#7ddc8a" : data.verdict === "no_thinking" ? "#e8c76a" : "#ff8a80";
                    status.textContent = `${icon} ${data.message}` + (data.answer ? ` (answer: ${data.answer})` : "");
                } catch (error) {
                    status.style.color = "#ff8a80";
                    status.textContent = "⚠ " + String((error && error.message) || error);
                } finally {
                    testing = false;
                    testButton.name = "🧪 Test thinking";
                    app.graph.setDirtyCanvas(true, true);
                }
            });
            node.addDOMWidget("easy_ollama_think_status", "status", status, { serialize: false, getMinHeight: () => 44 });
            node.setSize([Math.max(node.size[0], 360), Math.max(node.size[1], node.computeSize()[1])]);
            return result;
        };

        // a workflow saved before the think choice existed (or by the version that had a button in its place) holds a
        // null there: it means "default"
        const onConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const result = onConfigure ? onConfigure.apply(this, arguments) : undefined;
            const think = widgetOf(this, "think");
            const values = (think && think.options && think.options.values) || [];
            if (think && !values.includes(think.value)) think.value = "default";
            // an older workflow holds a button's null where the switch now sits: that must not turn the answer off
            const use = widgetOf(this, "use_answer");
            if (use && typeof use.value !== "boolean") use.value = true;
            // an older workflow holds a button's null where the server list now sits
            const list = widgetOf(this, "addresses");
            if (list && typeof list.value !== "string") list.value = "[]";
            if (this.easyOllamaHostsRestore) this.easyOllamaHostsRestore();
            return result;
        };

        // The answer goes into the box: it is saved with the workflow and in the metadata of what the workflow makes
        // (that copy is taken when a run is queued, so only an answer that exists by then, e.g. from the button, is in it).
        const onExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (message) {
            if (onExecuted) onExecuted.apply(this, arguments);
            if (message && message.problem) this.easyOllamaProblem = String(message.problem[0] || "");
            if (!message || !message.answer) return;
            const answerWidget = widgetOf(this, "answer");
            if (answerWidget) {
                answerWidget.value = message.answer[0];
                app.graph.setDirtyCanvas(true, true);
            }
        };
    },
});
