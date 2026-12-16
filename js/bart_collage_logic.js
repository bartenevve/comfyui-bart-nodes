// Pure logic of the Image Collage Picker's widget (no DOM, so it runs under `node` in the tests).
// Keep in step with imagecollage/selection.py: the preview must lay the pictures out exactly as the node will.

export const MAX_IMAGES = 64;
export const MIN_CELL = 16;
export const BACKGROUND_CSS = { white: "#ffffff", gray: "#7f7f7f", black: "#000000" };

// the manual list is stored as one path per line
export function parseList(text) {
    const seen = new Set();
    const paths = [];
    for (const raw of String(text || "").replace(/\r/g, "\n").split("\n")) {
        const path = raw.trim();
        if (!path || seen.has(path)) continue;
        seen.add(path);
        paths.push(path);
    }
    return paths;
}

export function formatList(paths) {
    return paths.join("\n");
}

// [columns, rows] of the smallest near-square grid that holds `count` cells
export function gridShape(count) {
    const columns = Math.ceil(Math.sqrt(count));
    return [columns, Math.ceil(count / columns)];
}

// [{ x, y, width, height }] of each cell in a `side` square, or null when the cells would be too small to be pictures
export function cellRects(count, side, gap) {
    if (!(count >= 1)) return null;
    const [columns, rows] = gridShape(count);
    const width = Math.floor((side - gap * (columns + 1)) / columns);
    const height = Math.floor((side - gap * (rows + 1)) / rows);
    if (width < MIN_CELL || height < MIN_CELL) return null;
    const rects = [];
    for (let index = 0; index < count; index++) {
        const row = Math.floor(index / columns);
        const column = index % columns;
        const inRow = Math.min(columns, count - row * columns);
        const shift = ((columns - inRow) * (width + gap)) / 2;
        rects.push({
            x: Math.floor(gap + column * (width + gap) + shift + 0.5),
            y: gap + row * (height + gap),
            width,
            height,
        });
    }
    return rects;
}

// "3 images · 2×2 grid · 1024×1024"
export function describe(count, side) {
    if (!count) return "no images chosen";
    const [columns, rows] = gridShape(count);
    return `${count} image${count === 1 ? "" : "s"} · ${columns}×${rows} grid · ${side}×${side}`;
}
