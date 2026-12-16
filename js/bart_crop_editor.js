// The crop box editor shared by Smart Load Image and Image Picker: the geometry of a box dragged over an image (pure
// functions, all in pixels of the ORIGINAL image) and the overlay that shows the box over a displayed <img> and lets
// a mouse or finger drag it.
export const MIN_SIDE = 8;
export const CURSORS = {
    nw: "nwse-resize", se: "nwse-resize", ne: "nesw-resize", sw: "nesw-resize",
    n: "ns-resize", s: "ns-resize", e: "ew-resize", w: "ew-resize",
};

export const clamp = (value, low, high) => Math.min(Math.max(value, low), Math.max(low, high));

// ---- geometry, all in pixels of the ORIGINAL image ------------------------

export function ratioOf(lock, width, height) {
    if (!lock || lock === "free") return null;
    if (lock === "original") return width / height;
    const [a, b] = lock.split(":").map(Number);
    return a / b;
}

// (width, height) on the snap grid, inside maxW x maxH, with a ratio close to
// `ratio`. 16:9 can't always be exact on a grid (896x504 isn't a multiple of 64),
// so among the pairs whose ratio error is within 2 points of the best one the
// one nearest `wantW` wins (or the largest when there is no wanted width) -
// snapping each side on its own could turn 16:9 into 2:1.
export function snapPair(ratio, step, maxW, maxH, wantW) {
    const maxWi = Math.max(1, Math.floor(maxW / step));
    const maxHi = Math.max(1, Math.floor(maxH / step));
    const candidates = [];
    for (let wi = 1; wi <= maxWi; wi++) {
        const exact = (wi * step) / ratio / step;
        for (const hi of new Set([Math.floor(exact), Math.ceil(exact)])) {
            if (hi < 1 || hi > maxHi) continue;
            candidates.push({ w: wi * step, h: hi * step, error: Math.abs((wi * step) / (hi * step) / ratio - 1) });
        }
    }
    if (!candidates.length) return { w: maxWi * step, h: maxHi * step };
    const bestError = Math.min(...candidates.map((c) => c.error));
    const good = candidates.filter((c) => c.error <= bestError + 0.02);
    good.sort((a, b) =>
        wantW === undefined ? b.w * b.h - a.w * a.h : Math.abs(a.w - wantW) - Math.abs(b.w - wantW) || a.error - b.error
    );
    return { w: good[0].w, h: good[0].h };
}

// Largest box of `ratio` that fits `bounds`, centred on `center`. With a snap
// grid both sides are multiples of it; positions stay whole pixels.
export function fitBox(bounds, center, ratio, snap) {
    let w = bounds.w;
    let h = w / ratio;
    if (h > bounds.h) {
        h = bounds.h;
        w = h * ratio;
    }
    if (snap > 1) {
        ({ w, h } = snapPair(ratio, snap, bounds.w, bounds.h));
    }
    return placeBox(center, w, h, bounds, snap);
}

export function placeBox(center, w, h, bounds, snap) {
    const step = Math.max(snap, 1);
    w = Math.max(Math.min(MIN_SIDE, bounds.w), Math.floor(Math.min(w, bounds.w) / step) * step || Math.min(w, bounds.w));
    h = Math.max(Math.min(MIN_SIDE, bounds.h), Math.floor(Math.min(h, bounds.h) / step) * step || Math.min(h, bounds.h));
    w = Math.round(w);
    h = Math.round(h);
    const x = clamp(Math.round(center.x - w / 2), bounds.x, bounds.x + bounds.w - w);
    const y = clamp(Math.round(center.y - h / 2), bounds.y, bounds.y + bounds.h - h);
    return { x, y, w, h };
}

// New box while dragging. `handle` is "move", "new" or one of n/ne/e/se/s/sw/w/nw.
export function dragBox(handle, start, p0, p, ratio, W, H, snap) {
    const step = Math.max(snap, 1);
    if (handle === "move") {
        return {
            x: Math.round(clamp(start.x + (p.x - p0.x), 0, W - start.w)),
            y: Math.round(clamp(start.y + (p.y - p0.y), 0, H - start.h)),
            w: start.w,
            h: start.h,
        };
    }

    // x-span [x1, x2] and y-span [y1, y2]: x1/y1 is the anchored end, x2/y2 the end
    // following the pointer; an axis the handle doesn't touch keeps the start box
    let x1, x2, y1, y2;
    let xMoves = true;
    let yMoves = true;
    if (handle === "new") {
        x1 = p0.x; y1 = p0.y; x2 = p.x; y2 = p.y;
    } else {
        const right = start.x + start.w;
        const bottom = start.y + start.h;
        if (handle.includes("e")) { x1 = start.x; x2 = p.x; }
        else if (handle.includes("w")) { x1 = right; x2 = p.x; }
        else { x1 = start.x; x2 = right; xMoves = false; }
        if (handle.includes("s")) { y1 = start.y; y2 = p.y; }
        else if (handle.includes("n")) { y1 = bottom; y2 = p.y; }
        else { y1 = start.y; y2 = bottom; yMoves = false; }
    }
    x2 = clamp(x2, 0, W);
    y2 = clamp(y2, 0, H);
    // direction of the drag; when the pointer sits exactly on the anchor, grow towards the side
    // that has room (an anchor on the far border would otherwise leave zero room: 0 / 0 -> NaN)
    const sx = x2 > x1 ? 1 : x2 < x1 ? -1 : x1 >= W ? -1 : 1;
    const sy = y2 > y1 ? 1 : y2 < y1 ? -1 : y1 >= H ? -1 : 1;
    let w = Math.abs(x2 - x1);
    let h = Math.abs(y2 - y1);
    const cx = start.x + start.w / 2;
    const cy = start.y + start.h / 2;

    // room in the drag direction; an axis kept centred has room on both sides
    let maxW = sx > 0 ? W - x1 : x1;
    let maxH = sy > 0 ? H - y1 : y1;
    if (!xMoves) maxW = 2 * Math.min(cx, W - cx);
    if (!yMoves) maxH = 2 * Math.min(cy, H - cy);

    if (ratio) {
        if (xMoves && yMoves) w = Math.max(w, h * ratio);
        else if (xMoves) { /* width drives */ }
        else w = h * ratio;
        h = w / ratio;
        const f = Math.min(1, w > 0 ? maxW / w : 1, h > 0 ? maxH / h : 1);
        w *= f;
        h *= f;
    } else {
        w = Math.min(w, maxW);
        h = Math.min(h, maxH);
    }

    // snap sizes to the grid (rounded to nearest, but never past the room left)
    const snapSize = (size, room) => {
        let s = step > 1 ? Math.round(size / step) * step : Math.round(size);
        if (s > room) s = step > 1 ? Math.floor(room / step) * step : Math.floor(room);
        return Math.max(s, Math.min(Math.max(MIN_SIDE, step), Math.floor(room)));
    };
    if (ratio && step > 1) {
        ({ w, h } = snapPair(ratio, step, maxW, maxH, w));
    } else {
        w = snapSize(w, maxW);
        h = snapSize(h, maxH);
    }

    const x = xMoves ? (sx > 0 ? x1 : x1 - w) : (ratio ? cx - w / 2 : start.x);
    const y = yMoves ? (sy > 0 ? y1 : y1 - h) : (ratio ? cy - h / 2 : start.y);
    return {
        x: Math.round(clamp(x, 0, W - w)),
        y: Math.round(clamp(y, 0, H - h)),
        w: Math.round(w),
        h: Math.round(h),
    };
}

const HANDLE_PLACE = {
    nw: [0, 0], n: [50, 0], ne: [100, 0], e: [100, 50], se: [100, 100], s: [50, 100], sw: [0, 100], w: [0, 50],
};
// A press only becomes a drag once the pointer has travelled a few pixels: a plain click on
// empty space must keep the crop that is there, not replace it with a minimum-size box.
const DRAG_THRESHOLD_PX = 4;

// The box drawn over `img` (which sits in the positioned element `stage`) and its pointer handling.
//   nat()          -> { w, h }  size of the original image (0 until known)
//   getBox()       -> { x, y, w, h }  the box in original pixels (the whole image when nothing is cropped)
//   setBox(box)    called while dragging
//   ratio(), snap()  the aspect lock (a number or null) and the snap grid
//   interactive()  false: the box is only shown (clicks pass through to whatever is under it)
// Returns { update } - call it after anything that moves the image or changes the box.
export function createCropOverlay({ stage, img, nat, getBox, setBox, ratio, snap, interactive = () => true }) {
    const overlay = document.createElement("div");
    overlay.style.cssText = "position:absolute;cursor:crosshair;display:none;";
    const rectEl = document.createElement("div");
    rectEl.style.cssText =
        "position:absolute;box-sizing:border-box;border:1px solid #fff;cursor:move;" +
        "box-shadow:0 0 0 9999px rgba(0,0,0,0.55);" +
        "background-image:linear-gradient(to right,transparent 33.2%,rgba(255,255,255,.35) 33.3%,transparent 33.5%," +
        "transparent 66.5%,rgba(255,255,255,.35) 66.6%,transparent 66.8%)," +
        "linear-gradient(to bottom,transparent 33.2%,rgba(255,255,255,.35) 33.3%,transparent 33.5%," +
        "transparent 66.5%,rgba(255,255,255,.35) 66.6%,transparent 66.8%);";
    const handles = [];
    for (const [name, [left, top]] of Object.entries(HANDLE_PLACE)) {
        // the grab area is a 32px square (a fingertip), the visible knob inside it 10px; the
        // widget is scaled with the canvas zoom, so on a zoomed-out graph both shrink together
        const handle = document.createElement("div");
        handle.dataset.handle = name;
        handle.style.cssText =
            `position:absolute;left:${left}%;top:${top}%;width:32px;height:32px;margin:-16px 0 0 -16px;` +
            `display:flex;align-items:center;justify-content:center;cursor:${CURSORS[name]};touch-action:none;`;
        const knob = document.createElement("div");
        knob.style.cssText = "width:10px;height:10px;background:#fff;border:1px solid #222;box-sizing:border-box;pointer-events:none;";
        handle.appendChild(knob);
        rectEl.appendChild(handle);
        handles.push(handle);
    }
    overlay.appendChild(rectEl);
    stage.appendChild(overlay);

    function update() {
        const { w: natW, h: natH } = nat();
        if (!natW || !img.clientWidth) {
            overlay.style.display = "none";
            return;
        }
        const active = interactive();
        // covers exactly the displayed image, wherever flex put it
        overlay.style.display = "";
        overlay.style.left = img.offsetLeft + "px";
        overlay.style.top = img.offsetTop + "px";
        overlay.style.width = img.clientWidth + "px";
        overlay.style.height = img.clientHeight + "px";
        overlay.style.pointerEvents = active ? "" : "none";
        for (const handle of handles) handle.style.display = active ? "flex" : "none";
        const box = getBox();
        rectEl.style.left = (box.x / natW) * 100 + "%";
        rectEl.style.top = (box.y / natH) * 100 + "%";
        rectEl.style.width = (box.w / natW) * 100 + "%";
        rectEl.style.height = (box.h / natH) * 100 + "%";
        // nothing cropped: no dimming, the box would only outline the whole picture
        const cropped = box.w < natW || box.h < natH;
        rectEl.style.boxShadow = cropped ? "0 0 0 9999px rgba(0,0,0,0.55)" : "none";
    }

    function toSource(event) {
        const { w: natW, h: natH } = nat();
        const bounds = img.getBoundingClientRect();
        return {
            x: clamp(((event.clientX - bounds.left) / bounds.width) * natW, 0, natW),
            y: clamp(((event.clientY - bounds.top) / bounds.height) * natH, 0, natH),
        };
    }

    // One pointer at a time: a second finger (a pinch, a resting palm) must not take over the
    // drag or end it when it lifts.
    let drag = null;
    overlay.addEventListener("pointerdown", (event) => {
        const { w: natW, h: natH } = nat();
        if (!natW || !interactive() || event.button !== 0 || drag || event.isPrimary === false) return;
        event.preventDefault();
        event.stopPropagation();
        const start = getBox();
        // with nothing cropped the box IS the whole image: dragging inside it
        // can only mean "draw a new one" (moving it would do nothing)
        const wholeImage = start.w >= natW && start.h >= natH;
        const handle = event.target.dataset.handle || (rectEl.contains(event.target) && !wholeImage ? "move" : "new");
        overlay.setPointerCapture(event.pointerId);
        drag = {
            handle, start, p0: toSource(event), pointerId: event.pointerId,
            screenX: event.clientX, screenY: event.clientY, moved: false,
        };
    });
    overlay.addEventListener("pointermove", (event) => {
        if (!drag || event.pointerId !== drag.pointerId) return;
        if (!drag.moved) {
            if (Math.hypot(event.clientX - drag.screenX, event.clientY - drag.screenY) < DRAG_THRESHOLD_PX) return;
            drag.moved = true;
        }
        const { w: natW, h: natH } = nat();
        const box = dragBox(drag.handle, drag.start, drag.p0, toSource(event), ratio(), natW, natH, snap());
        if ([box.x, box.y, box.w, box.h].every(Number.isFinite) && box.w >= 1 && box.h >= 1) setBox(box);
    });
    const endDrag = (event) => {
        if (!drag || event.pointerId !== drag.pointerId) return;
        const moved = drag.moved;
        drag = null;
        try { overlay.releasePointerCapture(event.pointerId); } catch (e) { /* already released */ }
        if (moved) {
            // cancelling pointerdown also cancels the mouseup that follows it, and the frontend's
            // change tracker (undo history, the "modified" marker, autosave) looks for that one
            try { window.dispatchEvent(new MouseEvent("mouseup", { bubbles: true })); } catch (e) { /* ignore */ }
        }
    };
    overlay.addEventListener("pointerup", endDrag);
    overlay.addEventListener("pointercancel", endDrag);
    overlay.addEventListener("lostpointercapture", endDrag);

    return { update };
}
