export const clamp = (v: number, lo: number, hi: number) =>
  Math.max(lo, Math.min(v, hi));

export function bindMapInteractions(
  root: HTMLDivElement,
  signal: AbortSignal,
  pan: (dx: number, dy: number) => void,
  zoomAt: (factor: number, x?: number, y?: number) => void,
) {
  const pointers = new Map<number, PointerEvent>();
  function gesture() {
    const [a, b] = pointers.values();
    return b
      ? [
          (a.clientX + b.clientX) / 2,
          (a.clientY + b.clientY) / 2,
          Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY),
        ]
      : [a.clientX, a.clientY, 0];
  }
  root.addEventListener(
    "pointerdown",
    (e) => {
      if (e.button !== 0 || (e.target as Element).closest("button")) return;
      root.setPointerCapture(e.pointerId);
      pointers.set(e.pointerId, e);
      root.classList.add("dragging");
    },
    { signal },
  );
  root.addEventListener(
    "pointermove",
    (e) => {
      if (!pointers.has(e.pointerId)) return;
      const [x, y, d] = gesture();
      pointers.set(e.pointerId, e);
      const [u, v, l] = gesture();
      pan(u - x, v - y);
      if (d > 2 && l > 2)
        zoomAt(l / d, u, v - root.getBoundingClientRect().top);
    },
    { signal },
  );
  root.addEventListener(
    "lostpointercapture",
    (e) => {
      pointers.delete(e.pointerId);
      if (!pointers.size) root.classList.remove("dragging");
    },
    { signal },
  );
  root.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      zoomAt(
        Math.exp(-clamp(e.deltaY, -150, 150) * 0.0025),
        e.clientX,
        e.clientY - root.getBoundingClientRect().top,
      );
    },
    { signal, passive: false },
  );
  root.addEventListener(
    "dblclick",
    (e) => {
      if (!(e.target as Element).closest("button"))
        zoomAt(1.5, e.clientX, e.clientY - root.getBoundingClientRect().top);
    },
    { signal },
  );
  root.addEventListener(
    "keydown",
    (e) => {
      if (e.key === "+" || e.key === "=") zoomAt(1.35);
      if (e.key === "-") zoomAt(1 / 1.35);
      if (e.key.startsWith("Arrow")) {
        e.preventDefault();
        pan(
          (Number(e.key === "ArrowLeft") - Number(e.key === "ArrowRight")) * 60,
          (Number(e.key === "ArrowUp") - Number(e.key === "ArrowDown")) * 60,
        );
      }
    },
    { signal },
  );
}
