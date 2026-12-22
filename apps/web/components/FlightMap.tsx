import {
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type RefObject,
} from "react";
import { Locate, Plus, Minus, List } from "lucide-react";
import {
  colors,
  labels,
  merc,
  snapshot,
  type Flight,
  type Preferences,
} from "../lib/flights";
import {
  paintBase,
  paintRoute,
  project,
  type Camera,
  type Paths,
} from "../lib/cartography";

type Props = {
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
const clamp = (v: number, lo: number, hi: number) =>
  Math.max(lo, Math.min(v, hi));
export default function FlightMap(props: Props) {
  const { flights, selected, settings, panel, select, listOpen, toggleList } =
    props;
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
            (Number(e.key === "ArrowLeft") - Number(e.key === "ArrowRight")) *
              60,
            (Number(e.key === "ArrowUp") - Number(e.key === "ArrowDown")) * 60,
          );
        }
      },
      { signal },
    );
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
  return (
    <>
      <div
        ref={surface}
        id="viewport"
        tabIndex={0}
        role="region"
        aria-label="Carte interactive des vols en Europe. Flèches pour se déplacer, plus et moins pour zoomer."
      >
        <canvas ref={base} />
        <canvas ref={route} />
        <div id="markers" className={settings.numbers ? "allnums" : ""}>
          {flights.map((f) => (
            <button
              key={f.no}
              ref={(el) => {
                if (el) markers.current.set(f.id, el);
                else markers.current.delete(f.id);
              }}
              className={"marker" + (f === selected ? " chosen" : "")}
              onClick={() => select(f)}
              style={{ "--status": colors[f.status] } as CSSProperties}
              aria-label={[
                f.no,
                f.airline,
                f.from + " vers " + f.to,
                labels[f.status],
              ].join(", ")}
            >
              <svg viewBox="0 0 32 32" aria-hidden="true">
                <use href="#jet" />
              </svg>
              <span className="tag">{f.no}</span>
            </button>
          ))}
        </div>
      </div>
      {error && (
        <div role="alert" className="error">
          Fond de carte indisponible.{" "}
          <button onClick={() => location.reload()}>Réessayer</button>
        </div>
      )}
      <div className="maptools">
        <button
          className="square"
          title="Recentrer sur l’Europe"
          aria-label="Recentrer sur l’Europe"
          onClick={() => actions.current.home()}
        >
          <Locate />
        </button>
        <div>
          <button
            id="plus"
            className="square"
            aria-label="Zoom avant"
            onClick={() => actions.current.zoom(1.35)}
          >
            <Plus />
          </button>
          <button
            className="square"
            aria-label="Zoom arrière"
            onClick={() => actions.current.zoom(1 / 1.35)}
          >
            <Minus />
          </button>
        </div>
      </div>
      <div className="mapbottom">
        <button id="list" aria-expanded={listOpen} onClick={toggleList}>
          <List />
          Liste des vols
        </button>
        {legend.km > 0 && (
          <div id="scale" style={{ width: legend.pixels }}>
            {legend.km} km
          </div>
        )}
      </div>
      <div className="credit">
        Natural Earth ·{" "}
        <a
          href="https://www.openstreetmap.org/copyright"
          target="_blank"
          rel="noopener"
        >
          © OpenStreetMap
        </a>
      </div>
    </>
  );
}
