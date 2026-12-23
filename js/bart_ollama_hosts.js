// The screen where an Ollama server address is chosen or typed, in the style of the model picker: a text field for
// any address, and cards for the addresses already known (the ones on the node, those of other Easy Ollama nodes and
// the ones used before), each with what the server is doing right now: answering, busy, without the model, not there.
// Shared module for js/easy_ollama.js, with no extension of its own.
//
// Like the other pickers of this pack it is opened from a real DOM <button> and ignores taps in its first moments,
// so the finger that opened it cannot choose anything.
import { STATUS, addFound, addHost, hostKey, moveRow, removeAt, toggleHost } from "./bart_host_list_logic.js";
import { attachRowDrag } from "./bart_row_drag.js";

const TAP_GUARD_MS = 350;
const KNOWN_KEY = "bart_ollama_known_hosts";
const MAX_KNOWN = 24;
const PING_AT_ONCE = 4;
const PING_TTL_MS = 10000;

const pings = new Map(); // key -> { at, promise }

// what /easy_ollama/ping says about `address` for `model` (cached for a few seconds)
export function pingHost(address, model, force = false) {
    const key = hostKey(address) + "|" + (model || "");
    const hit = pings.get(key);
    if (!force && hit && Date.now() - hit.at < PING_TTL_MS) return hit.promise;
    const promise = fetch("/easy_ollama/ping", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ address, model: model || "" }),
    }).then(async (resp) => {
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok || data.error) return { state: "down", detail: data.error || "HTTP " + resp.status, seconds: 0 };
        return data;
    }).catch((error) => ({ state: "down", detail: String((error && error.message) || error), seconds: 0 }));
    pings.set(key, { at: Date.now(), promise });
    return promise;
}

let scanning = null;

// What the computer running ComfyUI finds on its own private networks (POST /easy_ollama/discover, see ollama_chat/discover.py):
// {networks, scanned, found: [{address, detail, seconds}], seconds, complete}. One scan at a time.
export function findServers() {
    if (scanning) return scanning;
    scanning = fetch("/easy_ollama/discover", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
    }).then(async (resp) => {
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok || data.error) throw new Error(data.error || "HTTP " + resp.status);
        return data;
    }).finally(() => {
        scanning = null;
    });
    return scanning;
}

// the words under the search button
function scanSummary(data) {
    const where = (data.networks || []).join(", ") || "no private network";
    if (!data.networks || !data.networks.length) return "This computer is not on a private network (192.168.x.x, 10.x.x.x, 172.16-31.x.x): nothing to search.";
    const tail = `${data.scanned} addresses of ${where} asked in ${data.seconds} s` + (data.complete ? "" : " (stopped at the time limit)");
    if (!data.found.length) return `No Ollama server found: ${tail}. It must listen on the network (OLLAMA_HOST=0.0.0.0) on port 11434.`;
    return `Found ${data.found.length}: ${data.found.map((f) => f.address).join(", ")} (${tail}).`;
}

// the button and the line under it that both screens show; `onFound(addresses)` gets the addresses found, in order
function makeFinder(onFound) {
    const button = el("button", "eoh-btn", "🔍 Find Ollama servers on the network");
    button.type = "button";
    const line = el("div", "eoh-note", "Asks the addresses of this computer's own network (port 11434) for an Ollama. Found servers are added in order, localhost stays last.");
    async function run() {
        button.disabled = true;
        button.textContent = "⏳ Looking…";
        line.textContent = "Asking the addresses of the local network, this takes a few seconds…";
        try {
            const data = await findServers();
            line.textContent = scanSummary(data);
            if (data.found && data.found.length) onFound(data.found.map((f) => f.address));
        } catch (error) {
            line.textContent = "⚠ " + String((error && error.message) || error);
        } finally {
            button.disabled = false;
            button.textContent = "🔍 Find Ollama servers on the network";
        }
    }
    return { button, line, run };
}

function loadKnown() {
    try {
        const list = JSON.parse(localStorage.getItem(KNOWN_KEY) || "[]");
        return Array.isArray(list) ? list.filter((item) => typeof item === "string") : [];
    } catch (e) {
        return [];
    }
}

export function rememberHost(address) {
    const list = [address, ...loadKnown().filter((item) => hostKey(item) !== hostKey(address))].slice(0, MAX_KNOWN);
    try {
        localStorage.setItem(KNOWN_KEY, JSON.stringify(list));
    } catch (e) {
        /* private mode: the screen just forgets the addresses */
    }
}

const STYLE = `
.eoh-overlay{position:fixed;inset:0;z-index:10000;background:rgba(0,0,0,.86);display:flex;justify-content:center;
  font-family:system-ui,-apple-system,sans-serif;color:#eee}
.eoh-panel{display:flex;flex-direction:column;width:100%;height:100%;max-width:900px;background:#1c1c1e;min-height:0}
@media (min-width:900px){.eoh-overlay{padding:3vh 3vw}.eoh-panel{border-radius:14px;overflow:hidden;box-shadow:0 10px 50px rgba(0,0,0,.6)}}
.eoh-head{display:flex;align-items:center;gap:8px;padding:8px 10px;padding-top:calc(8px + env(safe-area-inset-top));border-bottom:1px solid #333}
.eoh-head input{flex:1;min-width:0;font-size:16px;min-height:44px;padding:0 12px;border-radius:10px;border:1px solid #484848;
  background:#2c2c2e;color:#eee;box-sizing:border-box}
.eoh-btn{min-height:44px;min-width:44px;padding:0 14px;font-size:15px;border-radius:10px;border:1px solid #484848;background:#2c2c2e;
  color:#eee;cursor:pointer;touch-action:manipulation;-webkit-tap-highlight-color:transparent;white-space:nowrap}
.eoh-btn:active{background:#3a3a3c}
.eoh-btn:disabled{opacity:.45;cursor:default}
.eoh-btn.primary{background:#1d6f3a;border-color:#4ad37a}
.eoh-note{padding:8px 12px;font-size:13px;opacity:.75;border-bottom:1px solid #333}
.eoh-list{flex:1;min-height:0;overflow-y:auto;-webkit-overflow-scrolling:touch;overscroll-behavior:contain;padding:10px;
  display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));grid-auto-rows:max-content;gap:10px;align-content:start}
@media (max-width:520px){.eoh-list{grid-template-columns:minmax(0,1fr)}}
.eoh-card{display:flex;flex-direction:column;gap:4px;padding:10px;background:#262628;border:2px solid transparent;border-radius:10px;color:inherit;
  cursor:pointer;text-align:left;touch-action:manipulation;-webkit-tap-highlight-color:transparent;font:inherit;user-select:none;-webkit-user-select:none}
.eoh-card.current{border-color:#4ad37a}
.eoh-card .t{font-size:14px;font-weight:600;word-break:break-all;display:flex;gap:8px;align-items:baseline}
.eoh-card .s{font-size:12px;opacity:.8}
.eoh-dot{display:inline-block;width:10px;height:10px;border-radius:50%;flex:none}
.eoh-empty{grid-column:1/-1;padding:24px;text-align:center;opacity:.7}
.eoh-scroll{flex:1;min-height:0;overflow-y:auto;-webkit-overflow-scrolling:touch;overscroll-behavior:contain;padding:10px}
.eoh-rows{display:flex;flex-direction:column;gap:8px}
.eoh-row{display:flex;gap:8px;align-items:center;background:#262628;border-radius:10px;padding:6px 8px}
.eoh-row.off .eoh-main{opacity:.5}
.eoh-handle{min-width:26px;min-height:44px;display:flex;align-items:center;justify-content:center;cursor:grab;opacity:.55;
  touch-action:none;user-select:none;-webkit-user-select:none;font-size:18px}
.eoh-main{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
.eoh-main .t{font-size:14px;font-weight:600;word-break:break-all;display:flex;gap:8px;align-items:baseline}
.eoh-main .s{font-size:12px;opacity:.8}
.eoh-btn.on{background:#1d6f3a;border-color:#4ad37a;font-weight:700;min-width:60px}
.eoh-sub{margin:16px 2px 8px;font-size:13px;opacity:.75}
.eoh-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:10px}
@media (max-width:520px){.eoh-grid{grid-template-columns:minmax(0,1fr)}}
.eoh-findbar{padding:8px 10px 0;display:flex}
.eoh-findbar .eoh-btn{flex:1}
.eoh-foot{padding:6px 12px calc(6px + env(safe-area-inset-bottom));font-size:12px;opacity:.75;border-top:1px solid #333}
`;

function injectStyle() {
    if (document.getElementById("eoh-style")) return;
    const style = document.createElement("style");
    style.id = "eoh-style";
    style.textContent = STYLE;
    document.head.appendChild(style);
}

function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

let openScreen = null;

/**
 * Open the screen. `current` is the address being changed ("" when one is being added), `known` the addresses to show as
 * cards (besides the ones remembered), `model` the model the node needs (so a card can say whether the server has it),
 * `taken` the addresses already on the node. `onSelect(address)` gets the chosen or typed one.
 */
export function openHostPicker({ current = "", known = [], taken = [], model = "", onSelect, onFound = null }) {
    if (openScreen) openScreen.close();
    injectStyle();
    const guardFrom = performance.now();
    const guarded = () => performance.now() - guardFrom < TAP_GUARD_MS;

    const overlay = el("div", "eoh-overlay");
    const panel = el("div", "eoh-panel");
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", "Choose an Ollama server");
    const closeButton = el("button", "eoh-btn", "✕");
    closeButton.type = "button";
    const input = el("input");
    input.type = "text";
    input.placeholder = "Address: localhost, 192.168.1.5, myhost:11500, http://host:11434";
    input.autocomplete = "off";
    input.autocapitalize = "off";
    input.spellcheck = false;
    input.value = current;
    const useButton = el("button", "eoh-btn primary", current ? "✓ Use" : "＋ Add");
    useButton.type = "button";
    const head = el("div", "eoh-head");
    head.append(closeButton, input, useButton);
    const note = el(
        "div",
        "eoh-note",
        "The node asks its servers in the order of its list, and goes on to the next one when a server does not answer, is busy or does not have the model" +
            (model ? ` (${model})` : "") + ". Type an address, or tap one below."
    );
    const list = el("div", "eoh-list");
    const foot = el("div", "eoh-foot", "Dots: green answers and has the model · yellow answers without the model · orange busy · red not answering.");
    panel.append(head, note);
    if (onFound) {
        const finder = makeFinder((addresses) => {
            close();
            onFound(addresses);
        });
        finder.button.addEventListener("click", () => {
            if (!guarded()) finder.run();
        });
        const bar = el("div", "eoh-findbar");
        bar.append(finder.button);
        panel.append(bar, finder.line);
    }
    panel.append(list, foot);
    overlay.appendChild(panel);

    let closed = false;
    function close() {
        if (closed) return;
        closed = true;
        if (openScreen && openScreen.close === close) openScreen = null;
        document.removeEventListener("keydown", onKey, true);
        overlay.remove();
    }
    function choose(address) {
        const typed = String(address || "").trim();
        if (!typed) return;
        rememberHost(typed);
        close();
        if (onSelect) onSelect(typed);
    }
    function onKey(event) {
        if (event.key === "Escape") {
            event.stopPropagation();
            close();
        }
    }
    document.addEventListener("keydown", onKey, true);
    closeButton.addEventListener("click", () => {
        if (!guarded()) close();
    });
    overlay.addEventListener("click", (event) => {
        if (event.target === overlay && !guarded()) close();
    });
    useButton.addEventListener("click", () => {
        if (!guarded()) choose(input.value);
    });
    input.addEventListener("keydown", (event) => {
        if (event.key === "Enter") {
            event.preventDefault();
            choose(input.value);
        }
    });

    // the cards: what is on this node and others, then what was used before, without doubles
    const seen = new Set();
    const addresses = [];
    for (const address of [...known, ...taken, ...loadKnown()]) {
        const key = hostKey(address);
        if (!address || seen.has(key)) continue;
        seen.add(key);
        addresses.push(address);
    }
    if (!seen.has(hostKey("localhost"))) addresses.push("localhost");

    const cards = new Map();
    function paint(address, result) {
        const card = cards.get(address);
        if (!card) return;
        const [color, text] = STATUS[result ? result.state : "checking"] || STATUS.unknown;
        card.dot.style.background = color;
        card.status.textContent = result ? `${text} · ${result.detail}${result.seconds ? ` · ${result.seconds} s` : ""}` : text;
    }
    for (const address of addresses) {
        const card = el("button", "eoh-card" + (hostKey(address) === hostKey(current) ? " current" : ""));
        card.type = "button";
        const title = el("div", "t");
        const dot = el("span", "eoh-dot");
        title.append(dot, address);
        const status = el("div", "s");
        card.append(title, status);
        const used = taken.some((item) => hostKey(item) === hostKey(address));
        if (used && hostKey(address) !== hostKey(current)) card.append(el("div", "s", "already on the node: choosing it switches it on"));
        card.addEventListener("click", () => {
            if (!guarded()) choose(address);
        });
        list.appendChild(card);
        cards.set(address, { dot, status });
        paint(address, null);
    }
    if (!addresses.length) list.appendChild(el("div", "eoh-empty", "No addresses yet: type one above."));

    // look at a few servers at a time: a dozen unreachable ones must not hold the screen back
    (async () => {
        const queue = addresses.slice();
        const worker = async () => {
            while (queue.length && !closed) {
                const address = queue.shift();
                paint(address, await pingHost(address, model));
            }
        };
        await Promise.all(Array.from({ length: Math.min(PING_AT_ONCE, queue.length) }, worker));
    })();

    document.body.appendChild(overlay);
    setTimeout(() => input.focus(), 50);
    openScreen = { close };
    return openScreen;
}

/**
 * The whole server list on one screen, for the short form of the node: the servers in the order they are asked in
 * (ON / OFF, drag to reorder, ✕), a field to add any address, and cards for the addresses known from other nodes and
 * earlier. `rows` is [{ address, enabled }] (see bart_host_list_logic.js); every change goes to `onChange(rows)`.
 * `model` is the model the node needs, so each dot can say whether that server has it.
 */
export function openHostList({ rows, known = [], model = "", onChange }) {
    if (openScreen) openScreen.close();
    injectStyle();
    let current = rows.map((row) => ({ ...row }));
    const guardFrom = performance.now();
    const guarded = () => performance.now() - guardFrom < TAP_GUARD_MS;
    const states = new Map(); // host key -> the last ping answer

    const overlay = el("div", "eoh-overlay");
    const panel = el("div", "eoh-panel");
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", "Ollama servers");
    const closeButton = el("button", "eoh-btn", "✕");
    closeButton.type = "button";
    closeButton.title = "Close";
    const input = el("input");
    input.type = "text";
    input.placeholder = "Add a server: localhost, 192.168.1.5, myhost:11500, http://host:11434";
    input.autocomplete = "off";
    input.autocapitalize = "off";
    input.spellcheck = false;
    const addButton = el("button", "eoh-btn primary", "＋ Add");
    addButton.type = "button";
    const head = el("div", "eoh-head");
    head.append(closeButton, input, addButton);
    const note = el(
        "div",
        "eoh-note",
        "The node asks the servers from the top, and goes on to the next one when a server does not answer, is busy or does not have the model" +
            (model ? ` (${model})` : "") + ". Drag ⋮⋮ to change the order. One server always stays ON."
    );
    const finder = makeFinder((addresses) => {
        const before = current.length;
        change(addFound(current, addresses));
        finder.line.textContent += current.length > before ? " Added to the list." : " They are on the list already.";
    });
    finder.button.addEventListener("click", () => {
        if (!guarded()) finder.run();
    });
    const findBar = el("div", "eoh-findbar");
    findBar.append(finder.button);
    const scroll = el("div", "eoh-scroll");
    const rowsBox = el("div", "eoh-rows");
    const sub = el("div", "eoh-sub", "Other known addresses: tap one to add it");
    const grid = el("div", "eoh-grid");
    scroll.append(rowsBox, sub, grid);
    const foot = el("div", "eoh-foot", "Dots: green answers and has the model · yellow answers without the model · orange busy · red not answering.");
    panel.append(head, note, findBar, finder.line, scroll, foot);
    overlay.appendChild(panel);

    let closed = false;
    function close() {
        if (closed) return;
        closed = true;
        if (openScreen && openScreen.close === close) openScreen = null;
        document.removeEventListener("keydown", onKey, true);
        overlay.remove();
    }
    function onKey(event) {
        if (event.key === "Escape") {
            event.stopPropagation();
            close();
        }
    }
    document.addEventListener("keydown", onKey, true);
    closeButton.addEventListener("click", () => {
        if (!guarded()) close();
    });
    overlay.addEventListener("click", (event) => {
        if (event.target === overlay && !guarded()) close();
    });

    function change(next) {
        current = next;
        if (onChange) onChange(current.map((row) => ({ ...row })));
        render();
        look();
    }
    function add(address) {
        const typed = String(address || "").trim();
        if (!typed) return;
        rememberHost(typed);
        input.value = "";
        change(addHost(current, typed));
    }
    addButton.addEventListener("click", () => {
        if (!guarded()) add(input.value);
    });
    input.addEventListener("keydown", (event) => {
        if (event.key === "Enter") {
            event.preventDefault();
            add(input.value);
        }
    });

    function statusOf(address) {
        const result = states.get(hostKey(address));
        const [color, text] = STATUS[result ? result.state : "checking"] || STATUS.unknown;
        return { color, line: result ? `${text} · ${result.detail}${result.seconds ? ` · ${result.seconds} s` : ""}` : text };
    }

    function makeRow(row, index) {
        const line = el("div", "eoh-row" + (row.enabled ? "" : " off"));
        const handle = el("div", "eoh-handle", "⋮⋮");
        handle.title = "Drag to change the order the servers are asked in";
        attachRowDrag({
            handle,
            line,
            index,
            getLines: () => [...rowsBox.children],
            onMove: (from, to) => change(moveRow(current, from, to)),
            onDone: render,
        });
        const toggle = el("button", "eoh-btn" + (row.enabled ? " on" : ""), row.enabled ? "ON" : "OFF");
        toggle.type = "button";
        toggle.title = row.enabled ? "Asked. Switch off to leave it out (one server always stays on)." : "Switch this server on";
        toggle.addEventListener("click", () => change(toggleHost(current, index)));
        const { color, line: statusLine } = statusOf(row.address);
        const main = el("div", "eoh-main");
        const title = el("div", "t");
        const dot = el("span", "eoh-dot");
        dot.style.background = color;
        title.append(dot, row.address);
        main.append(title, el("div", "s", statusLine));
        const remove = el("button", "eoh-btn", "✕");
        remove.type = "button";
        remove.title = current.length > 1 ? "Remove this server from the list" : "The node needs at least one server";
        remove.disabled = current.length <= 1;
        remove.addEventListener("click", () => change(removeAt(current, index)));
        line.append(handle, toggle, main, remove);
        return line;
    }

    function render() {
        rowsBox.replaceChildren(...current.map(makeRow));
        const taken = new Set(current.map((row) => hostKey(row.address)));
        const seen = new Set(taken);
        const cards = [];
        for (const address of [...known, ...loadKnown()]) {
            const key = hostKey(address);
            if (!address || seen.has(key)) continue;
            seen.add(key);
            cards.push(address);
        }
        if (!seen.has(hostKey("localhost"))) cards.push("localhost");
        grid.replaceChildren(
            ...cards.map((address) => {
                const card = el("button", "eoh-card");
                card.type = "button";
                const title = el("div", "t");
                const dot = el("span", "eoh-dot");
                const { color, line } = statusOf(address);
                dot.style.background = color;
                title.append(dot, address);
                card.append(title, el("div", "s", line));
                card.addEventListener("click", () => {
                    if (!guarded()) add(address);
                });
                return card;
            })
        );
        sub.style.display = cards.length ? "" : "none";
    }

    // look at a few servers at a time (the rows first): a dozen unreachable ones must not hold the screen back
    async function look() {
        const wanted = [...current.map((row) => row.address), ...[...grid.querySelectorAll(".t")].map((t) => t.textContent)];
        const queue = wanted.filter((address, i) => wanted.findIndex((other) => hostKey(other) === hostKey(address)) === i && !states.has(hostKey(address)));
        for (const address of queue) states.set(hostKey(address), null);
        const worker = async () => {
            while (queue.length && !closed) {
                const address = queue.shift();
                states.set(hostKey(address), await pingHost(address, model));
                if (!closed) render();
            }
        };
        await Promise.all(Array.from({ length: Math.min(PING_AT_ONCE, queue.length) }, worker));
    }

    render();
    look();
    document.body.appendChild(overlay);
    setTimeout(() => input.focus(), 50);
    openScreen = { close };
    return openScreen;
}
