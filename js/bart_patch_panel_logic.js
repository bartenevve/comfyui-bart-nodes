// The decisions of the Patch Panel node that need no graph: how many slot pairs it should have, what a slot is
// called and what type it takes. Kept apart from js/patch_panel.js (which talks to the canvas) so that they can be
// unit-tested under `node`.

export const MAX_PAIRS = 64;

// `used[i]` tells whether pair i has a link on its input or on its output. One free pair is always kept after the last
// used one (and there is always at least one pair), so that there is a slot to drop the next link on.
export function desiredPairs(used) {
    let last = -1;
    used.forEach((flag, index) => {
        if (flag) last = index;
    });
    return Math.min(MAX_PAIRS, last + 2);
}

// The input of a pair is named after the input(s) its output feeds: one name as it is, several as "first +N".
export function slotLabel(names, fallback) {
    const unique = [...new Set((names || []).filter((name) => typeof name === "string" && name.trim()))];
    if (!unique.length) return fallback;
    return unique.length === 1 ? unique[0] : `${unique[0]} +${unique.length - 1}`;
}

const isConcrete = (type) => typeof type === "string" && type !== "" && type !== "*";

// What a pair carries: the type of what feeds it, else the type its output goes to, else anything.
export function pickType(sourceType, targetTypes) {
    if (isConcrete(sourceType)) return sourceType;
    const target = (targetTypes || []).find(isConcrete);
    return target || "*";
}
