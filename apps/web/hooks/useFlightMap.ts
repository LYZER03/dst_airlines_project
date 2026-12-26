import { useEffect, useRef, useState, type RefObject } from "react";
import { merc, snapshot, type Flight, type Preferences } from "../lib/flights";
import { bindMapInteractions, clamp } from "../lib/mapInteractions";
import {
  paintBase,
  paintRoute,
  project,
  type Camera,
  type Paths,
} from "../lib/cartography";

export type MapProps = {
  flights: Flight[];
  selected: Flight | null;
  select: (flight: Flight) => void;
  following: boolean;
  stopFollowing: () => void;
  settings: Preferences;
  time: RefObject<number>;
  listOpen: boolean;
  toggleList: () => void;
  panel: RefObject<HTMLElement | null>;
};

export function useFlightMap(props: MapProps) {
  const { panel } = props;
  const surface = useRef<HTMLDivElement>(null),
    base = useRef<HTMLCanvasElement>(null),
    route = useRef<HTMLCanvasElement>(null);
  const markers = useRef(new Map<number, HTMLButtonElement>());
  const [legend, setLegend] = useState({ km: 0, pixels: 0 });
  const [error, setError] = useState(false);
  const actions = useRef({ zoom: (_factor: number) => {}, home: () => {} });
  const live = useRef(props);
  useEffect(() => {
    live.current = props;
  });
  useEffect(() => {
    const root = surface.current!,
      g = base.current!.getContext("2d")!,
      t = route.current!.getContext("2d")!;
    const controller = new AbortController(),
      { signal } = controller;
    let paths: Paths | undefined,
      dirty = true,
      lastLabels = -100,
      frame = 0,
      lastPaint = -1;
    const relief = new Image();
    relief.onload = () => {
      dirty = true;
    };
    relief.src = "/relief.webp";
    fetch("/map.json", { signal })
      .then((res) => {
        if (!res.ok) throw Error();
        return res.json();
      })
      .then((data) => {
        paths = {
          land: new Path2D(data.land),
          borders: new Path2D(data.borders),
          lakes: new Path2D(data.lakes),
        };
        dirty = true;
      })
      .catch(() => {
        if (!signal.aborted) setError(true);
      });
    document.fonts.ready.then(() => {
      dirty = true;
    });
    let dragged = false;
    let zoom = 1,
      homeScale = 1;
    const view: Camera = {
      width: 0,
      height: 0,
      scale: 1,
      cx: 7.25,
      cy: merc(48.15),
      originX: 0,
      originY: 0,
    };
    function layout() {
      const width = root.clientWidth,
        height = root.clientHeight,
        mobile = width <= 760;
      const f = live.current.selected,
        rect = panel.current?.getBoundingClientRect();
      const usable = f && !mobile && rect ? rect.left - 14 : width;
      const bottom =
        f && mobile && rect
          ? Math.max(100, rect.top - root.getBoundingClientRect().top)
          : height;
      const pad = mobile ? (width < 600 ? 94 : 55) : 48;
      homeScale = mobile
        ? Math.min(usable / 23, Math.max(8, (bottom - 38) / 20))
        : Math.min(usable / 37, Math.max(6, (height - 60) / 33.2));
      zoom = mobile && !f ? 0.675 : 1;
      let cx = 7.25,
        cy = merc(48.15);
      if (f) {
        const a = f.position(0),
          b = f.position(1),
          pos = snapshot(f, live.current.time.current).pos;
        if (
          mobile ||
          Math.abs(pos[0] - cx) * homeScale > usable / 2 - 50 ||
          Math.abs(pos[1] - cy) * homeScale > (bottom - pad) / 2 - 65
        ) {
          cx = (a[0] + b[0]) / 2;
          cy = (a[1] + b[1]) / 2;
          zoom = clamp(
            Math.min(
              1.35,
              (usable - 175) / Math.abs(a[0] - b[0]) / homeScale,
              Math.max(85, bottom - pad - 68) /
                Math.abs(a[1] - b[1]) /
                homeScale,
            ),
            0.5,
            1.35,
          );
        }
      }
      if (live.current.following) zoom = 2.2;
      Object.assign(view, {
        cx,
        cy,
        width,
        height,
        originX: usable * 0.5 + (mobile && f ? 18 : 0),
        originY: (bottom + pad) * 0.5,
        scale: homeScale * zoom,
      });
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      for (const ctx of [g, t]) {
        ctx.canvas.width = Math.round(width * dpr);
        ctx.canvas.height = Math.round(height * dpr);
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }
      dirty = true;
    }
    function pan(dx: number, dy: number) {
      if (live.current.following) {
        dragged = true;
        live.current.stopFollowing();
      }
      view.cx = clamp(view.cx - dx / view.scale, -15, 38);
      view.cy = clamp(view.cy + dy / view.scale, merc(35), merc(63));
      dirty = true;
    }
    function zoomAt(factor: number, x = view.originX, y = view.originY) {
      const initial = view.scale;
      zoom = clamp(zoom * factor, 0.5, 8);
      view.scale = homeScale * zoom;
      if (!live.current.following)
        pan(
          (x - view.originX) * (1 - view.scale / initial),
          (y - view.originY) * (1 - view.scale / initial),
        );
      dirty = true;
    }
    actions.current = {
      zoom: zoomAt,
      home: () => {
        live.current.stopFollowing();
        layout();
      },
    };
    const resize = new ResizeObserver(layout);
    resize.observe(root);
    let observedPanel = panel.current;
    if (observedPanel) resize.observe(observedPanel);
    bindMapInteractions(root, signal, pan, zoomAt);
    let prev = live.current;
    function render() {
      frame = requestAnimationFrame(render);
      if (panel.current !== observedPanel) {
        if (observedPanel) resize.unobserve(observedPanel);
        observedPanel = panel.current;
        if (observedPanel) resize.observe(observedPanel);
      }
      const p = live.current,
        elapsed = p.time.current;
      if (
        p.selected !== prev.selected ||
        p.flights !== prev.flights ||
        (p.following !== prev.following && !dragged)
      )
        layout();
      if (p.settings !== prev.settings) dirty = true;
      if (!p.following) dragged = false;
      prev = p;
      if (!dirty && elapsed === lastPaint) return;
      lastPaint = elapsed;
      const aircraft = p.flights.map((f) => snapshot(f, elapsed)),
        active = aircraft.find((f) => f.id === p.selected?.id);
      if (
        active &&
        p.following &&
        Math.hypot(view.cx - active.pos[0], view.cy - active.pos[1]) *
          view.scale >
          0.5
      ) {
        [view.cx, view.cy] = active.pos;
        dirty = true;
      }
      if (paths && (dirty || elapsed - lastLabels > 48)) {
        const next = paintBase(
          g,
          view,
          paths,
          relief,
          p.settings,
          aircraft,
          active,
        );
        setLegend((old) =>
          old.km === next.km && Math.abs(old.pixels - next.pixels) < 0.5
            ? old
            : next,
        );
        lastLabels = elapsed;
        dirty = false;
      }
      t.clearRect(0, 0, view.width, view.height);
      if (active) paintRoute(t, view, active);
      for (const f of aircraft) {
        const el = markers.current.get(f.id);
        if (!el) continue;
        const [x, y] = project(view, f.pos);
        el.style.transform =
          "translate3d(" + (x - 21) + "px," + (y - 21) + "px,0)";
        el.style.setProperty("--angle", f.angle + "deg");
        el.dataset.ready = "";
      }
    }
    layout();
    render();
    return () => {
      controller.abort();
      resize.disconnect();
      cancelAnimationFrame(frame);
      relief.onload = null;
    };
  }, [panel]);
  return { surface, base, route, markers, legend, error, actions };
}
