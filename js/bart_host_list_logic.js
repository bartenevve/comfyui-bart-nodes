// The list of Ollama servers of Easy Ollama, as plain functions on rows [{ address, enabled }]: no DOM, no graph.
// The order is the order the servers are asked in, a row can be switched off, and at least one row is always ON
// (like the Model Selector's list), so the node always has a server to ask.
export const MAX_HOSTS = 16;
export const DEFAULT_ADDRESS = "localhost";

// What two spellings of one server have in common ("localhost" = "http://localhost:11434/"), to avoid doubles.
export function hostKey(text) {
    let value = String(text || "").trim().toLowerCase() || DEFAULT_ADDRESS;
    const bare = !value.includes("://");
    if (bare) value = "http://" + value;
    value = value.replace(/\/+$/, "");
    if (bare && !/:\d+$/.test(value.replace(/^http:\/\/\[[^\]]*\]/, "h"))) value += ":11434";
    return value;
}

const clean = (rows) => {
    const seen = new Set();
    const out = [];
    for (const row of rows) {
        const address = String((row && row.address) || "").trim();
        if (!address || seen.has(hostKey(address))) continue;
        seen.add(hostKey(address));
        out.push({ address, enabled: !row || row.enabled !== false });
        if (out.length >= MAX_HOSTS) break;
    }
    return out;
};

// At least one ON: when the saved list has none switched on (a hand edit), the first row takes it.
const withOneOn = (rows) => (rows.length && !rows.some((row) => row.enabled) ? rows.map((row, i) => ({ ...row, enabled: i === 0 })) : rows);

// `text` is the saved list (JSON), `address` the node's single address (what older workflows hold). No list: the address alone.
export function parseHosts(text, address) {
    let data = [];
    try {
        data = JSON.parse(text || "[]");
    } catch (e) {
        data = [];
    }
    const rows = clean(Array.isArray(data) ? data.map((row) => (typeof row === "string" ? { address: row, enabled: true } : row)) : []);
    if (rows.length) return withOneOn(rows);
    const single = String(address || "").trim();
    return [{ address: single || DEFAULT_ADDRESS, enabled: true }];
}

export const serializeHosts = (rows) => JSON.stringify(rows.map((row) => ({ address: row.address, enabled: row.enabled })));

// what the node's own `address` holds: the first server that is ON
export const firstOn = (rows) => (rows.find((row) => row.enabled) || rows[0] || { address: DEFAULT_ADDRESS }).address;

export function addHost(rows, address) {
    const typed = String(address || "").trim();
    if (!typed || rows.length >= MAX_HOSTS) return rows;
    const at = rows.findIndex((row) => hostKey(row.address) === hostKey(typed));
    if (at >= 0) return rows.map((row, i) => (i === at ? { ...row, enabled: true } : row)); // it is there: just switch it on
    return [...rows, { address: typed, enabled: true }];
}

// The servers a search found, added in the order they were found (the rows already there stay where they are and are not
// doubled). `localhost` is always the last row: the found servers go in before it, and a localhost row that was higher up
// is moved down to the end. localhost is not added when it is not on the list.
export function addFound(rows, addresses) {
    const own = hostKey("localhost");
    let next = rows.slice();
    const local = next.filter((row) => hostKey(row.address) === own);
    next = next.filter((row) => hostKey(row.address) !== own);
    for (const address of addresses || []) {
        const typed = String(address || "").trim();
        if (!typed || next.length + local.length >= MAX_HOSTS) continue;
        if (hostKey(typed) === own || next.some((row) => hostKey(row.address) === hostKey(typed))) continue;
        next.push({ address: typed, enabled: true });
    }
    return withOneOn([...next, ...local]);
}

// the last ON row can not be switched off
export function toggleHost(rows, index) {
    if (index < 0 || index >= rows.length) return rows;
    const row = rows[index];
    if (row.enabled && rows.filter((r) => r.enabled).length === 1) return rows;
    return rows.map((r, i) => (i === index ? { ...r, enabled: !r.enabled } : r));
}

// removing the only ON row hands the job to the first row left
export function removeAt(rows, index) {
    if (index < 0 || index >= rows.length) return rows;
    return withOneOn(rows.filter((_, i) => i !== index));
}

// another address for a row, which keeps its place and its ON / OFF; one that is on the list already is only switched on
export function replaceAt(rows, index, address) {
    const typed = String(address || "").trim();
    if (!typed || index < 0 || index >= rows.length) return rows;
    const at = rows.findIndex((row, i) => i !== index && hostKey(row.address) === hostKey(typed));
    if (at >= 0) return rows.map((row, i) => (i === at ? { ...row, enabled: true } : row));
    return rows.map((row, i) => (i === index ? { ...row, address: typed } : row));
}

export function moveRow(rows, from, to) {
    if (from === to || from < 0 || to < 0 || from >= rows.length || to >= rows.length) return rows;
    const next = rows.slice();
    const [moved] = next.splice(from, 1);
    next.splice(to, 0, moved);
    return next;
}

// the dot of a row, from what /easy_ollama/ping says
export const STATUS = {
    ok: ["#4ad37a", "answers and has the model"],
    missing: ["#e8c76a", "answers, but does not have the model"],
    busy: ["#f08a3c", "busy (HTTP 429 / 503)"],
    down: ["#e5534b", "not answering"],
    unknown: ["#8aa0b8", "answers (it does not list its models)"],
    checking: ["#777", "checking..."],
};
