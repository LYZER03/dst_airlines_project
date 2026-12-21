import {
  airports,
  cities,
  countries,
  rad,
  merc,
  inv,
  type Aircraft,
  type Point,
  type Preferences,
} from "./flights";
export type Paths = Record<"land" | "borders" | "lakes", Path2D>;
export type Camera = {
  width: number;
  height: number;
  scale: number;
  cx: number;
  cy: number;
  originX: number;
  originY: number;
};
export function project(view: Camera, [x, y]: Point): Point {
  return [
    view.originX + (x - view.cx) * view.scale,
    view.originY - (y - view.cy) * view.scale,
  ];
}
export function paintBase(
  geo: CanvasRenderingContext2D,
  view: Camera,
  paths: Paths,
  relief: HTMLImageElement,
  settings: Preferences,
  flights: Aircraft[],
  selected?: Aircraft,
) {
  const { width, height, scale, cx, cy, originX, originY } = view;
  const point = (p: Point) => project(view, p);
  const ll = (x: number, y: number) => point([x, merc(y)]);
  const g = geo;

  g.fillStyle = "#0a1626";
  g.fillRect(0, 0, width, height);
  g.save();
  g.translate(originX - cx * scale, originY + cy * scale);
  g.scale(scale / 1000, scale / 1000);
  g.fillStyle = "#1c2b3d";
  g.fill(paths.land, "evenodd");
  if (settings.terrain && relief.naturalWidth) {
    g.save();
    g.clip(paths.land, "evenodd");
    g.globalCompositeOperation = "luminosity";
    g.globalAlpha = 0.072;
    g.drawImage(
      relief,
      -48000,
      -merc(75) * 1000,
      130000,
      (merc(75) - merc(14)) * 1000,
    );
    g.restore();
  }
  g.lineJoin = "round";
  g.strokeStyle = "#40516a";
  g.lineWidth = (0.72 * 1000) / scale;
  g.stroke(paths.land);
  g.fillStyle = "#0c192a";
  g.fill(paths.lakes, "evenodd");
  g.lineWidth = (1 * 1000) / scale;
  g.strokeStyle = "#4b5b71";
  g.stroke(paths.borders);
  g.restore();
  if (settings.places) labels(g);
  const k = scale / (111.195 * Math.cos(inv(cy) * rad));
  const km =
    [1000, 500, 300, 200, 100, 50, 30, 20, 10, 5, 2, 1].find(
      (x) => x * k < 115,
    ) || 1;
  return { km, pixels: km * k };
  function labels(g: CanvasRenderingContext2D) {
    const occupied: number[][] = [];
    for (const f of flights) {
      const [x, y] = point(f.pos);
      occupied.push([x, y, f === selected ? 47 : 20, f === selected ? 44 : 19]);
      if (f === selected) {
        occupied.push([x, y - 45, 68, 24]);
        for (const end of [0, 1]) {
          const [u, v] = point(f.position(end));
          occupied.push([
            u + (point(f.position(1 - end))[0] > u ? -33 : 33),
            v,
            56,
            24,
          ]);
        }
      }
    }
    function room(x: number, y: number, w: number, h: number) {
      if (
        occupied.some(
          (b) =>
            Math.abs(x - b[0]) < (w + b[2]) / 2 + 7 &&
            Math.abs(y - b[1]) < (h + b[3]) / 2 + 6,
        )
      )
        return false;
      occupied.push([x, y, w, h]);
      return true;
    }
    g.save();
    g.textAlign = "center";
    g.textBaseline = "middle";
    g.lineJoin = "round";
    g.lineWidth = 3;
    g.strokeStyle = "#132031ba";
    for (const [name, x, y] of [
      ["Mer du Nord", 2.4, 55.7],
      ["Mer Méditerranée", 6, 38.3],
      ["Océan Atlantique", -12.5, 46],
      ["Mer Baltique", 19, 56.2],
      ["Mer Noire", 34, 43.5],
    ] as const) {
      const [u, v] = ll(x, y);
      g.font = "italic 13px Inter";
      g.fillStyle = "#506881";
      g.letterSpacing = "1.5px";
      if (scale >= 18 && room(u, v, g.measureText(name).width, 16))
        g.fillText(name, u, v);
    }
    function towns(start: number, end: number) {
      g.letterSpacing = "0px";
      cities.slice(start, end).forEach(([name, x, y], i) => {
        if (
          selected &&
          [selected.from, selected.to].some((a) => airports[a][0] === name)
        )
          return;
        const [u, v] = ll(x, y);
        if (u < 0 || u > width || v < 0 || v > height) return;
        const major = i + start < 16;
        g.font = major ? "520 14px Inter" : "460 12px Inter";
        const w = g.measureText(name).width;
        if ((u < 75 && v > height - 245) || (v > height - 63 && u < 205))
          return;
        if (!room(u, v - 8, w + 4, 23)) return;
        g.fillStyle = major ? "#c3cfdc" : "#a0afc1";
        g.strokeText(name, u, v - 13);
        g.fillText(name, u, v - 13);
        g.beginPath();
        g.arc(u, v, major ? 2.45 : 1.75, 0, 2 * Math.PI);
        g.stroke();
        g.fill();
      });
    }
    towns(0, scale < 15 ? 10 : 17);
    if (scale > 10) {
      countries.forEach(([name, x, y, angle], i) => {
        const [u, v] = ll(x, y);
        if (u < 0 || u > width || v < 0 || v > height || (i > 6 && scale < 19))
          return;
        if (
          angle &&
          occupied.some(
            ([a, b]) => Math.abs(a - u) < 28 && Math.abs(b - v) < 60,
          )
        )
          return;
        g.font = "620 " + (i < 7 ? 13 : 12) + "px Inter";
        g.letterSpacing = i < 7 ? "2.1px" : "1.4px";
        if (!room(u, v, g.measureText(name).width, 16)) return;
        g.save();
        g.translate(u, v);
        g.rotate((angle || 0) * rad);
        g.fillStyle = "#7d90a8";
        g.fillText(name, 0, 0);
        g.restore();
      });
    }
    if (scale >= 15)
      towns(17, scale > 41 ? cities.length : scale > 21 ? 55 : 34);
    g.restore();
  }
}
export function paintRoute(
  track: CanvasRenderingContext2D,
  view: Camera,
  f: Aircraft,
) {
  const point = (p: Point) => project(view, p);
  const g = track;
  g.save();
  g.lineCap = "round";
  function path(from: number, to: number, color: string, dash: number[]) {
    g.beginPath();
    for (let i = 0; i <= 36; i++) {
      const xy = point(f.position(from + ((to - from) * i) / 36));
      if (i === 0) g.moveTo(...xy);
      else g.lineTo(...xy);
    }
    g.lineWidth = 2.6;
    g.strokeStyle = color;
    g.setLineDash(dash);
    g.stroke();
  }
  path(0, f.p, "#549fff", []);
  path(f.p, 1, "#cedff8", [6, 7]);
  g.setLineDash([]);
  for (const end of [0, 1]) {
    const [x, y] = point(f.position(end));
    g.fillStyle = end ? "#e1ebff" : "#559dff";
    g.beginPath();
    g.arc(x, y, 5, 0, Math.PI * 2);
    g.fill();
    g.strokeStyle = "#fff";
    g.lineWidth = 1.8;
    g.stroke();
    const side = point(f.position(1 - end))[0] > x ? -1 : 1;
    const offset = x + side * 35;
    g.fillStyle = "#101a2b";
    g.beginPath();
    g.roundRect(offset - 23, y - 12, 46, 24, 6);
    g.fill();
    g.lineWidth = 1;
    g.strokeStyle = "#64758d";
    g.stroke();
    g.font = "650 13px Inter";
    g.textAlign = "center";
    g.textBaseline = "middle";
    g.fillStyle = "white";
    g.fillText(end ? f.to : f.from, offset, y + 1);
  }
  g.restore();
}
