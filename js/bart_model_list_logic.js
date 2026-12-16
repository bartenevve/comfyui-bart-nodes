// The list of Model Selector, as plain functions on a state { ids: [...], active: "id" }: no DOM, no graph.
// One model is ON (`active`, always one of `ids` while the list is not empty), and the list can never be switched
// off altogether: only another row can take over.
export const MAX_MODELS = 64;

const clean = (ids) => {
    const seen = new Set();
    const out = [];
    for (const id of ids) {
        if (typeof id !== "string" || !id || seen.has(id)) continue;
        seen.add(id);
        out.push(id);
        if (out.length >= MAX_MODELS) break;
    }
    return out;
};

// `text` is the saved list (a JSON array of ids), `active` the saved `model`. A workflow from before the list
// existed has only `active`: it becomes a list of one. An active id the list lacks is added to it; an empty
// `active` makes the first row the ON one.
export function parseModels(text, active) {
    let data = [];
    try {
        data = JSON.parse(text || "[]");
    } catch (e) {
        data = [];
    }
    let ids = clean(Array.isArray(data) ? data : []);
    const wanted = typeof active === "string" ? active : "";
    if (wanted && !ids.includes(wanted)) ids = clean([...ids, wanted]);
    return { ids, active: ids.includes(wanted) ? wanted : ids[0] || "" };
}

export function serializeModels(state) {
    return JSON.stringify(state.ids);
}

// a model chosen on the picker screen: added at the end (once) and switched on
export function addModel(state, id) {
    if (!id) return state;
    const ids = clean([...state.ids, id]);
    return ids.includes(id) ? { ids, active: id } : state; // full list: nothing changes
}

// switching a row ON: it takes over from the one that was ON. The ON row itself stays ON (it can't be switched off).
export function activate(state, id) {
    return state.ids.includes(id) ? { ids: state.ids, active: id } : state;
}

// the ON row going away hands over to the one that moves into its place (or the one before it, at the end)
export function removeAt(state, index) {
    if (index < 0 || index >= state.ids.length) return state;
    const ids = state.ids.filter((_, i) => i !== index);
    if (state.ids[index] !== state.active) return { ids, active: state.active };
    return { ids, active: ids[Math.min(index, ids.length - 1)] || "" };
}

// another model chosen for a row: the row keeps its place and its ON / OFF. A model that is on the list already
// is not added twice; the choice then only switches that row on.
export function replaceAt(state, index, id) {
    if (!id || index < 0 || index >= state.ids.length) return state;
    if (state.ids.includes(id)) return activate(state, id);
    const ids = state.ids.slice();
    const was = ids[index];
    ids[index] = id;
    return { ids, active: state.active === was ? id : state.active };
}

export function moveRow(state, from, to) {
    if (from === to || from < 0 || to < 0 || from >= state.ids.length || to >= state.ids.length) return state;
    const ids = state.ids.slice();
    const [moved] = ids.splice(from, 1);
    ids.splice(to, 0, moved);
    return { ids, active: state.active };
}
