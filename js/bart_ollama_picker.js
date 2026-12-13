// The screen where an Ollama model is chosen: the models of the server the node points at as cards, with what each can
// do (vision, thinking, tools, ...), filters by ability and family, a search, sorting, and a panel with the details.
// Shared module for js/easy_ollama.js, with no extension of its own.
//
// Like the other pickers of this pack it is opened from a real DOM <button> and ignores taps in its first
// moments, so the finger that opened it cannot choose anything.

const TAP_GUARD_MS = 350;
const LIST_TTL_MS = 30000;
const PREFS_KEY = "bart_ollama_picker_prefs";
const ABILITIES = [
    ["vision", "👁 vision"],
    ["thinking", "🧠 thinking"],
    ["tools", "🔧 tools"],
    ["embedding", "🧮 embedding"],
];

const cache = new Map(); // address -> { at, promise }

export function fetchModels(address, force = false) {
    const hit = cache.get(address);
    if (!force && hit && Date.now() - hit.at < LIST_TTL_MS) return hit.promise;
    const promise = fetch("/easy_ollama/models", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ address }),
    }).then(async (resp) => {
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok || data.error) throw new Error(data.error || "HTTP " + resp.status);
        return data;
    });
    cache.set(address, { at: Date.now(), promise });
    promise.catch(() => {
        if (cache.get(address) && cache.get(address).promise === promise) cache.delete(address);
    });
    return promise;
}

function loadPrefs() {
    try {
        return JSON.parse(localStorage.getItem(PREFS_KEY) || "{}") || {};
    } catch (e) {
        return {};
    }
}

function savePrefs(prefs) {
    try {
        localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
    } catch (e) {
        /* private mode: the screen just forgets its sort order */
    }
}

export function formatSize(bytes) {
    if (!bytes) return "";
    if (bytes >= 2 ** 30) return (bytes / 2 ** 30).toFixed(bytes >= 10 * 2 ** 30 ? 0 : 1) + " GB";
    if (bytes >= 2 ** 20) return (bytes / 2 ** 20).toFixed(0) + " MB";
    return Math.max(1, Math.round(bytes / 1024)) + " KB";
}

const abilitiesOf = (model) => model.capabilities || [];
const familyOf = (model) => model.family || "unknown";

// a model matches when EVERY word of the query is found in its name, family, size, quantisation or abilities
export function matchesQuery(model, query) {
    const words = (query || "").toLowerCase().split(/\s+/).filter(Boolean);
    if (!words.length) return true;
    const haystack = [model.name, model.family, model.parameter_size, model.quantization, ...abilitiesOf(model)].join("\n").toLowerCase();
    return words.every((word) => haystack.includes(word));
}

const SORTS = {
    name: (a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" }),
    newest: (a, b) => (b.modified || "").localeCompare(a.modified || "") || a.name.localeCompare(b.name),
    size: (a, b) => b.size - a.size || a.name.localeCompare(b.name),
};

const STYLE = `
.eop-overlay{position:fixed;inset:0;z-index:10000;background:rgba(0,0,0,.86);display:flex;justify-content:center;
  font-family:system-ui,-apple-system,sans-serif;color:#eee}
.eop-panel{display:flex;flex-direction:column;width:100%;height:100%;max-width:1200px;background:#1c1c1e;min-height:0}
@media (min-width:900px){.eop-overlay{padding:3vh 3vw}.eop-panel{border-radius:14px;overflow:hidden;box-shadow:0 10px 50px rgba(0,0,0,.6)}}
.eop-head,.eop-filters{display:flex;align-items:center;gap:8px;padding:8px 10px;border-bottom:1px solid #333}
.eop-head{padding-top:calc(8px + env(safe-area-inset-top))}
.eop-filters{flex-wrap:wrap}
.eop-row{display:flex;gap:6px;flex-wrap:wrap;align-items:center;width:100%}
.eop-row .label{font-size:12px;opacity:.6;min-width:54px}
.eop-btn{min-height:44px;min-width:44px;padding:0 14px;font-size:15px;border-radius:10px;border:1px solid #484848;background:#2c2c2e;
  color:#eee;cursor:pointer;touch-action:manipulation;-webkit-tap-highlight-color:transparent;white-space:nowrap}
.eop-btn:active{background:#3a3a3c}
.eop-btn:disabled{opacity:.45;cursor:default}
.eop-btn.on{background:#1d4f86;border-color:#4aa3ff}
.eop-btn.primary{background:#1d6f3a;border-color:#4ad37a}
.eop-chip{min-height:34px;padding:0 12px;font-size:14px;border-radius:17px}
.eop-head input[type=search],.eop-filters select{font-size:16px;min-height:44px;padding:0 12px;border-radius:10px;
  border:1px solid #484848;background:#2c2c2e;color:#eee;box-sizing:border-box}
.eop-head input[type=search]{flex:1;min-width:0}
.eop-body{flex:1;min-height:0;display:flex;position:relative}
.eop-list{flex:1;min-width:0;overflow-y:auto;-webkit-overflow-scrolling:touch;overscroll-behavior:contain;padding:10px;
  display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));grid-auto-rows:max-content;gap:10px;align-content:start}
.eop-card{display:flex;flex-direction:column;gap:4px;padding:10px;background:#262628;border:2px solid transparent;border-radius:10px;color:inherit;
  cursor:pointer;text-align:left;touch-action:manipulation;-webkit-tap-highlight-color:transparent;font:inherit;
  user-select:none;-webkit-user-select:none}
.eop-card.current{border-color:#4ad37a}
.eop-card.selected{border-color:#4aa3ff}
.eop-card .t{font-size:14px;font-weight:600;word-break:break-all}
.eop-card .s{font-size:12px;opacity:.8;display:flex;flex-wrap:wrap;gap:4px 6px}
.eop-badge{background:#34343a;border-radius:6px;padding:0 6px}
.eop-badge.ab{background:#1d4f86}
.eop-detail{width:380px;max-width:46%;border-left:1px solid #333;overflow-y:auto;-webkit-overflow-scrolling:touch;padding:12px;font-size:14px;line-height:1.4}
@media (max-width:899px){.eop-detail{position:absolute;inset:0;width:auto;max-width:none;background:#1c1c1e;z-index:2}.eop-detail.hidden{display:none}}
@media (max-width:520px){.eop-list{grid-template-columns:minmax(0,1fr)}}
.eop-detail h3{margin:0 0 4px;font-size:16px;word-break:break-all}
.eop-detail h4{margin:14px 0 4px;font-size:12px;text-transform:uppercase;letter-spacing:.06em;opacity:.65}
.eop-kv{display:grid;grid-template-columns:auto 1fr;gap:2px 12px}
.eop-kv span:nth-child(odd){opacity:.6}
.eop-kv span:nth-child(even){word-break:break-word}
.eop-muted{opacity:.6}
.eop-empty{grid-column:1/-1;padding:24px;text-align:center;opacity:.7}
.eop-foot{padding:6px 12px calc(6px + env(safe-area-inset-bottom));font-size:12px;opacity:.75;border-top:1px solid #333}
`;

function injectStyle() {
    if (document.getElementById("eop-style")) return;
    const style = document.createElement("style");
    style.id = "eop-style";
    style.textContent = STYLE;
    document.head.appendChild(style);
}

function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

const abilityLabel = (name) => (ABILITIES.find(([key]) => key === name) || [name, name])[1];

let openPicker = null;

/** Open the screen for the server at `address`. `current` is the model name the node holds; `onSelect(name)` gets the chosen one. */
export function openOllamaPicker({ address, current = "", onSelect }) {
    if (openPicker) openPicker.close();
    injectStyle();
    let guardFrom = performance.now();
    const guarded = () => performance.now() - guardFrom < TAP_GUARD_MS;
    const prefs = loadPrefs();
    const state = {
        models: [],
        ability: "",
        family: "",
        query: "",
        sort: SORTS[prefs.sort] ? prefs.sort : "name",
        selected: null,
        loading: true,
        error: "",
        shownAddress: address,
    };

    const overlay = el("div", "eop-overlay");
    const panel = el("div", "eop-panel");
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", "Choose an Ollama model");
    const closeButton = el("button", "eop-btn", "✕");
    closeButton.type = "button";
    const search = el("input");
    search.type = "search";
    search.placeholder = "Search by name, family, ability";
    search.autocomplete = "off";
    const refresh = el("button", "eop-btn", "⟳");
    refresh.type = "button";
    refresh.title = "Ask the server again";
    const head = el("div", "eop-head");
    head.append(closeButton, search, refresh);

    const abilityRow = el("div", "eop-row");
    const familyRow = el("div", "eop-row");
    const sortRow = el("div", "eop-row");
    const sort = el("select");
    for (const [value, label] of [["name", "Name"], ["newest", "Newest"], ["size", "Largest"]]) {
        const option = el("option", "", label);
        option.value = value;
        sort.appendChild(option);
    }
    sort.value = state.sort;
    sortRow.append(el("span", "label", "Sort"), sort);
    const filters = el("div", "eop-filters");
    filters.append(abilityRow, familyRow, sortRow);

    const list = el("div", "eop-list");
    const detail = el("div", "eop-detail hidden");
    const body = el("div", "eop-body");
    body.append(list, detail);
    const foot = el("div", "eop-foot");
    panel.append(head, filters, body, foot);
    overlay.appendChild(panel);

    let closed = false;
    function close() {
        if (closed) return;
        closed = true;
        if (openPicker && openPicker.close === close) openPicker = null;
        document.removeEventListener("keydown", onKey, true);
        overlay.remove();
    }
    function choose(model) {
        close();
        if (onSelect) onSelect(model.name);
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

    const abilitiesKnown = () => state.models.some((m) => m.capabilities !== null);

    function visible() {
        return state.models
            .filter(
                (m) =>
                    (!state.ability || abilitiesOf(m).includes(state.ability)) &&
                    (!state.family || familyOf(m) === state.family) &&
                    matchesQuery(m, state.query)
            )
            .sort(SORTS[state.sort]);
    }

    function chipRow(row, title, entries, key, total) {
        row.replaceChildren(el("span", "label", title));
        const make = (label, value) => {
            const chip = el("button", "eop-btn eop-chip" + (state[key] === value ? " on" : ""), label);
            chip.type = "button";
            chip.addEventListener("click", () => {
                state[key] = value;
                renderFilters();
                renderList();
            });
            row.appendChild(chip);
        };
        make(`All (${total})`, "");
        for (const [value, label, count] of entries) make(`${label} (${count})`, value);
    }

    function renderFilters() {
        const total = state.models.length;
        if (abilitiesKnown()) {
            const entries = ABILITIES.map(([key, label]) => [key, label, state.models.filter((m) => abilitiesOf(m).includes(key)).length]).filter(
                (entry) => entry[2] > 0
            );
            chipRow(abilityRow, "Can do", entries, "ability", total);
            abilityRow.style.display = "";
        } else {
            abilityRow.style.display = "none"; // an older Ollama does not report abilities
        }
        const families = new Map();
        for (const model of state.models) families.set(familyOf(model), (families.get(familyOf(model)) || 0) + 1);
        const entries = [...families.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([name, count]) => [name, name, count]);
        chipRow(familyRow, "Family", entries, "family", total);
    }

    function makeCard(model) {
        const card = el("button", "eop-card");
        card.type = "button";
        if (model.name === current) card.classList.add("current");
        if (state.selected && state.selected.name === model.name) card.classList.add("selected");
        card.title = model.name;
        card.appendChild(el("div", "t", model.name));
        const abilities = el("div", "s");
        for (const ability of abilitiesOf(model)) {
            if (ABILITIES.some(([key]) => key === ability)) abilities.appendChild(el("span", "eop-badge ab", abilityLabel(ability)));
        }
        if (abilities.childNodes.length) card.appendChild(abilities);
        const facts = [model.family, model.parameter_size, model.quantization, formatSize(model.size)].filter(Boolean).join(" · ");
        if (facts) card.appendChild(el("div", "s", facts));
        card.addEventListener("click", (event) => {
            if (!guarded() && event.detail <= 1) select(model);
        });
        card.addEventListener("dblclick", () => {
            if (!guarded()) choose(model);
        });
        return card;
    }

    function renderList() {
        const shown = visible();
        list.replaceChildren();
        if (state.loading) list.appendChild(el("div", "eop-empty", "Asking " + state.shownAddress + "…"));
        else if (state.error) list.appendChild(el("div", "eop-empty", "Could not read the models: " + state.error));
        else if (!state.models.length) list.appendChild(el("div", "eop-empty", "This server has no models yet (ollama pull <name>)."));
        else if (!shown.length) list.appendChild(el("div", "eop-empty", "Nothing matches."));
        for (const model of shown) list.appendChild(makeCard(model));
        foot.textContent = state.loading || state.error ? "" : `${shown.length} of ${state.models.length} models on ${state.shownAddress}`;
    }

    function kv(pairs) {
        const grid = el("div", "eop-kv");
        for (const [key, value] of pairs) grid.append(el("span", "", key), el("span", "", String(value)));
        return grid;
    }

    function select(model) {
        state.selected = model;
        renderList();
        detail.classList.remove("hidden");
        detail.replaceChildren();
        const back = el("button", "eop-btn", "← Back");
        back.type = "button";
        back.style.display = window.matchMedia("(min-width: 900px)").matches ? "none" : "";
        back.addEventListener("click", () => detail.classList.add("hidden"));
        detail.appendChild(back);
        detail.appendChild(el("h3", "", model.name));
        const use = el("button", "eop-btn primary", current === model.name ? "Keep this model" : "Use this model");
        use.type = "button";
        use.style.cssText = "width:100%;margin-top:10px";
        use.addEventListener("click", () => {
            if (!guarded()) choose(model);
        });
        detail.appendChild(use);

        const abilities = el("div", "eop-row");
        if (model.capabilities === null) abilities.appendChild(el("span", "eop-muted", "this Ollama does not report abilities"));
        else if (!model.capabilities.length) abilities.appendChild(el("span", "eop-muted", "none reported"));
        for (const ability of model.capabilities || []) abilities.appendChild(el("span", "eop-badge ab", abilityLabel(ability)));
        detail.append(el("h4", "", "Can do"), abilities);

        const facts = [];
        if (model.family) facts.push(["family", model.family]);
        if (model.parameter_size) facts.push(["parameters", model.parameter_size]);
        if (model.quantization) facts.push(["quantisation", model.quantization]);
        if (model.format) facts.push(["format", model.format]);
        if (model.context_length) facts.push(["max context", model.context_length.toLocaleString()]);
        facts.push(["size on disk", formatSize(model.size) || "?"]);
        if (model.modified) facts.push(["modified", new Date(model.modified).toLocaleDateString()]);
        detail.append(el("h4", "", "Characteristics"), kv(facts));
        if ((model.capabilities || []).includes("thinking")) {
            detail.append(el("h4", "", "Thinking"), el("div", "eop-muted", "It can think. Use the node's test button to see which think values it accepts."));
        }
    }

    search.addEventListener("input", () => {
        state.query = search.value;
        renderList();
    });
    sort.addEventListener("change", () => {
        state.sort = sort.value;
        savePrefs({ ...loadPrefs(), sort: state.sort });
        renderList();
    });
    async function load(force) {
        state.loading = true;
        state.error = "";
        renderList();
        try {
            const data = await fetchModels(address, force);
            if (closed) return;
            state.models = data.models;
            state.shownAddress = data.address || address;
        } catch (e) {
            if (closed) return;
            state.error = e.message;
            state.models = [];
        }
        state.loading = false;
        renderFilters();
        renderList();
        const here = state.models.find((m) => m.name === current);
        if (here) {
            if (window.matchMedia("(min-width: 900px)").matches) select(here);
            const card = list.querySelector(".eop-card.current");
            if (card) card.scrollIntoView({ block: "center" });
        }
    }
    refresh.addEventListener("click", () => {
        if (!guarded()) load(true);
    });

    document.body.appendChild(overlay);
    overlay.tabIndex = -1;
    search.focus({ preventScroll: true });
    openPicker = { close };
    renderFilters();
    load(false);
    return { close };
}
