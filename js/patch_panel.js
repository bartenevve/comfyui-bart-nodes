// Bart's Patch Panel: a node with one input and one output per line that does nothing but pass the value on, so that the
// long wires can end on one node that sits next to the nodes that need them. Each input is named after the input its
// output is wired to; a free pair is always kept at the end (it grows and shrinks by itself); a pair takes the type of what
// is plugged into it.
//
// It is a virtual node, like Reroute: it is not in the prompt that is sent to the server, ComfyUI follows the links through
// it (input i -> output i) when it builds the prompt, so it needs no Python and no model of any type.
import { app } from "../../scripts/app.js";
import { desiredPairs, pickType, slotLabel } from "./bart_patch_panel_logic.js";

const NODE_TYPE = "BartPatchPanel";
const MIN_WIDTH = 240;

function linkOf(graph, id) {
    if (id === null || id === undefined) return null;
    if (typeof graph.getLink === "function") return graph.getLink(id) || null;
    if (graph.links) return (graph.links.get ? graph.links.get(id) : graph.links[id]) || null;
    return null;
}

const nameOf = (input) => (input && (input.label || input.localized_name || input.name)) || "";

app.registerExtension({
    name: "comfyui.bart_patch_panel",
    registerCustomNodes() {
        class PatchPanel extends LGraphNode {
            constructor(title) {
                super(title);
                this.isVirtualNode = true; // not sent to the server: the links through it are resolved by the frontend
                this.serialize_widgets = false;
                this.color = "#233a3d";
                this.bgcolor = "#35565a";
                this.addInput("in_1", "*");
                this.addOutput("", "*");
                this.setSize([MIN_WIDTH, this.computeSize()[1]]);
                this.__busy = false;
            }

            // all that depends on the links: names, types, and how many pairs there are
            refreshPairs() {
                const graph = this.graph;
                if (!graph || this.__busy) return;
                this.__busy = true;
                try {
                    const used = [];
                    for (let i = 0; i < this.inputs.length; i++) {
                        const input = this.inputs[i];
                        const output = this.outputs[i];
                        const inLink = linkOf(graph, input.link);
                        const outLinks = ((output && output.links) || []).map((id) => linkOf(graph, id)).filter(Boolean);
                        used.push(Boolean(inLink) || outLinks.length > 0);

                        let sourceType = null;
                        if (inLink) {
                            const origin = graph.getNodeById(inLink.origin_id);
                            const slot = origin && origin.outputs && origin.outputs[inLink.origin_slot];
                            sourceType = slot ? slot.type : inLink.type;
                        }
                        const targetNames = [];
                        const targetTypes = [];
                        for (const link of outLinks) {
                            const target = graph.getNodeById(link.target_id);
                            const slot = target && target.inputs && target.inputs[link.target_slot];
                            if (!slot) continue;
                            targetNames.push(nameOf(slot));
                            targetTypes.push(slot.type);
                        }
                        const type = pickType(sourceType, targetTypes);
                        input.label = slotLabel(targetNames, `in ${i + 1}`);
                        input.type = type;
                        if (output) {
                            output.type = type;
                            output.label = type === "*" ? " " : String(type);
                            output.name = output.label;
                        }
                        for (const link of [inLink, ...outLinks]) if (link) link.type = type;
                    }

                    const want = desiredPairs(used);
                    while (this.inputs.length < want) {
                        const number = this.inputs.length + 1;
                        this.addInput(`in_${number}`, "*").label = `in ${number}`;
                        this.addOutput(" ", "*").label = " ";
                    }
                    while (this.inputs.length > want) {
                        this.removeInput(this.inputs.length - 1);
                        this.removeOutput(this.outputs.length - 1);
                    }
                    const size = this.computeSize();
                    this.setSize([Math.max(this.size[0], MIN_WIDTH, size[0]), size[1]]);
                    graph.setDirtyCanvas(true, true);
                } finally {
                    this.__busy = false;
                }
            }

            // a connect / disconnect is announced before the link tables are final: look at them a moment later
            onConnectionsChange() {
                setTimeout(() => this.refreshPairs(), 0);
            }

            onAdded() {
                setTimeout(() => this.refreshPairs(), 0);
            }

            onAfterGraphConfigured() {
                this.refreshPairs();
            }
        }

        LiteGraph.registerNodeType(NODE_TYPE, PatchPanel);
        PatchPanel.title = "Bart's Patch Panel 🔌";
        PatchPanel.category = "Bart's nodes/Utils";
        PatchPanel.title_mode = LiteGraph.NORMAL_TITLE;
    },
});
