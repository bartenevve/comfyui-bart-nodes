// Drag a row of a list by its handle to change the order (mouse, finger or pen), shared by the Lora Selector and the
// Model Selector. The dragged row follows the pointer, a line shows where it will land, and `onMove(from, to)` is
// called when it is dropped somewhere else. `getLines()` gives the row elements in order; `onDone()` redraws.
export function attachRowDrag({ handle, line, index, getLines, onMove, onDone }) {
    handle.addEventListener("pointerdown", (event) => {
        if (event.button !== undefined && event.button !== 0) return;
        event.preventDefault();
        const lines = getLines();
        if (lines.length < 2) return;
        handle.setPointerCapture(event.pointerId);
        const centers = lines.map((el) => {
            const rect = el.getBoundingClientRect();
            return rect.top + rect.height / 2;
        });
        const startY = event.clientY;
        let target = index;
        line.style.opacity = "0.6";
        line.style.position = "relative";
        line.style.zIndex = "5";
        const move = (e) => {
            const dy = e.clientY - startY;
            line.style.transform = `translateY(${dy}px)`;
            const probe = centers[index] + dy;
            target = centers.reduce((best, c, i) => (Math.abs(c - probe) < Math.abs(centers[best] - probe) ? i : best), index);
            lines.forEach((el, i) => {
                el.style.boxShadow = i === target && target !== index ? (target > index ? "0 3px 0 #4aa3ff" : "0 -3px 0 #4aa3ff") : "";
            });
        };
        const finish = (e) => {
            handle.removeEventListener("pointermove", move);
            handle.removeEventListener("pointerup", finish);
            handle.removeEventListener("pointercancel", finish);
            if (e.type === "pointerup" && target !== index) onMove(index, target);
            onDone();
        };
        handle.addEventListener("pointermove", move);
        handle.addEventListener("pointerup", finish);
        handle.addEventListener("pointercancel", finish);
    });
}
