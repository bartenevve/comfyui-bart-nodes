// Small helpers shared by the two Easy Ollama nodes (js/easy_ollama.js and js/easy_ollama_simple.js).

export const widgetOf = (node, name) => (node.widgets || []).find((w) => w.name === name);

// hide a widget without removing it: an unknown type is not drawn, its value still serializes
export function hideWidget(widget) {
    widget.type = "easy_ollama_hidden";
    widget.computeSize = () => [0, -4];
    const el = widget.element || widget.inputEl;
    if (el && el.style) el.style.display = "none";
    widget.hidden = true;
}

// the node types that hold a server list (their `addresses` widget)
export const OLLAMA_NODES = ["BartEasyOllama", "BartEasyOllamaSimple"];

// the addresses on the other Easy Ollama nodes of the graph (of both kinds), for the "known addresses" cards
export function addressesOfOtherNodes(graph, node, parseHosts) {
    return ((graph && graph._nodes) || [])
        .filter((other) => other !== node && OLLAMA_NODES.includes(other.type))
        .flatMap((other) => parseHosts((widgetOf(other, "addresses") || {}).value, "").map((row) => row.address));
}

// How high an HTML widget may be. Without a maximum every one of them takes an equal share of a node that is made
// taller, so lists and one-line texts grew while the text fields stayed small.
export function limitHeight(widget, min, max) {
    if (!widget || !widget.options) return;
    widget.options.getMinHeight = () => min;
    if (max !== undefined) widget.options.getMaxHeight = () => max;
}
