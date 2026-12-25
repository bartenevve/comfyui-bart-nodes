// Format Detector's lists, without the DOM (see format_detector/selection.py, which the tests compare these with).
export const AUTO = "auto";
export const RANDOM = "random";
export const CUSTOM = "custom";
export const FORMATS = ["16:9", "9:16", "4:3", "3:4", "1:1", "21:9", "9:21", "3:2", "2:3", "5:4", "4:5", "2:1", "1:2"];
export const LANDSCAPE = ["16:9", "4:3", "3:2", "5:4", "2:1", "21:9"];
export const PORTRAIT = ["9:16", "3:4", "2:3", "4:5", "1:2", "9:21"];
export const SIZES = [[0.5, "0.5 MP"], [1.03, "1.03 (H3)"], [2, "2 MP"], [4, "4 MP"]];

// "16:9, 9:16" -> the known formats of it, in the order of FORMATS
export function parsePool(text) {
    const names = new Set(String(text || "").split(",").map((part) => part.trim()));
    return FORMATS.filter((name) => names.has(name));
}

export const serializePool = (names) => FORMATS.filter((name) => names.includes(name)).join(",");

// switch a format in or out of the draw; the last one stays
export function togglePool(pool, name) {
    if (!pool.includes(name)) return [...pool, name];
    return pool.length > 1 ? pool.filter((other) => other !== name) : pool;
}
