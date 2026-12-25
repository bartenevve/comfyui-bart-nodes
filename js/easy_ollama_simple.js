// Bart's Easy Ollama (Simple): the short form of the node. Only the prompt and the settings are fields; the servers and the
// model are chosen with two buttons that open screens of their own (the same screens as the Advanced node's). The string
// widgets that hold them (`address`, `model`, `addresses`) stay on the node, hidden, so saved workflows, the API format
// and links from other nodes keep working.
import { app } from "../../scripts/app.js";
import { openOllamaPicker } from "./bart_ollama_picker.js";
import { openHostList } from "./bart_ollama_hosts.js";
import { firstOn, parseHosts, serializeHosts } from "./bart_host_list_logic.js";
import { addressesOfOtherNodes, hideWidget, limitHeight, widgetOf } from "./bart_ollama_common.js";

const NODE_NAME = "BartEasyOllamaSimple";

const clip = (text, max) => (text.length > max ? text.slice(0, max - 1) + "…" : text);

function setup(node) {
    const addressWidget = widgetOf(node, "address");
    const modelWidget = widgetOf(node, "model");
    const listWidget = widgetOf(node, "addresses");
    if (!addressWidget || !modelWidget || !listWidget) return;
    for (const widget of [addressWidget, modelWidget, listWidget]) hideWidget(widget);

    const rows = () => parseHosts(listWidget.value, addressWidget.value);
    const saveRows = (next) => {
        listWidget.value = serializeHosts(next);
        addressWidget.value = firstOn(next); // the node's own `address` is the first server that is ON
        refresh();
    };

    const serversButton = node.addWidget("button", "", null, () => {
        openHostList({
            rows: rows(),
            known: addressesOfOtherNodes(app.graph, node, parseHosts),
            model: String(modelWidget.value || ""),
            onChange: saveRows,
        });
    });
    // not saved in the workflow (`serialize`) and not an input of the prompt (`options.serialize`)
    serversButton.serialize = false;
    serversButton.options.serialize = false;
    const modelButton = node.addWidget("button", "", null, () => {
        openOllamaPicker({
            address: firstOn(rows()),
            current: String(modelWidget.value || ""),
            onSelect: (name) => {
                modelWidget.value = name;
                if (modelWidget.callback) modelWidget.callback(name);
                refresh();
            },
        });
    });
    modelButton.serialize = false;
    modelButton.options.serialize = false;

    // the two buttons go above the prompt
    const promptAt = node.widgets.indexOf(widgetOf(node, "prompt"));
    for (const button of [serversButton, modelButton].reverse()) {
        node.widgets.splice(node.widgets.indexOf(button), 1);
        node.widgets.splice(Math.max(promptAt, 0), 0, button);
    }

    function refresh() {
        const list = rows();
        const on = list.filter((row) => row.enabled);
        serversButton.name = "🌐 Servers: " + clip(firstOn(list).replace(/^https?:\/\//, ""), 28) + (on.length > 1 ? `  (+${on.length - 1})` : "");
        const model = String(modelWidget.value || "").trim();
        modelButton.name = "📋 Model: " + (model ? clip(model, 32) : "choose…");
        app.graph.setDirtyCanvas(true, true);
    }
    limitHeight(widgetOf(node, "prompt"), 90);
    limitHeight(widgetOf(node, "settings"), 100, 190); // the room of a taller node is for the prompt
    node.easyOllamaSimpleRefresh = refresh;
    refresh();
    node.setSize([Math.max(node.size[0], 340), Math.max(node.size[1], node.computeSize()[1])]);
}

app.registerExtension({
    name: "comfyui.bart_easy_ollama_simple",
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_NAME) return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = onNodeCreated ? onNodeCreated.apply(this, arguments) : undefined;
            setup(this);
            return result;
        };

        // the saved values arrive after the node is created: the buttons must show them
        const onConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function (info) {
            const result = onConfigure ? onConfigure.apply(this, arguments) : undefined;
            // ComfyUI saves only the widgets that serialize (the buttons are left out) but hands the saved values back
            // by position in the whole widget list, buttons included. The buttons sit above the prompt, which would move
            // every value after them one or two places: put the values where they belong. (When the saved list is as long
            // as the whole widget list the buttons were saved too, and the positions were right to begin with.)
            const saved = info && info.widgets_values;
            const own = (this.widgets || []).filter((widget) => widget.serialize !== false && !(widget.options && widget.options.serialize === false));
            if (Array.isArray(saved) && saved.length === own.length && own.length !== (this.widgets || []).length) {
                own.forEach((widget, i) => {
                    if (saved[i] !== null && saved[i] !== undefined) widget.value = saved[i];
                });
            }
            const list = widgetOf(this, "addresses");
            if (list && typeof list.value !== "string") list.value = "[]";
            const address = widgetOf(this, "address");
            if (address && list) address.value = firstOn(parseHosts(list.value, address.value));
            if (this.easyOllamaSimpleRefresh) this.easyOllamaSimpleRefresh();
            return result;
        };
    },
});
