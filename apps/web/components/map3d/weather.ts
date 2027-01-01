import { field } from "./field";
import type { Map as GLMap } from "maplibre-gl";
import { Point } from "maplibre-gl";
import { rad, merc } from "../../lib/flights";
export type Weather = { clouds: boolean; wind: boolean; rain: boolean };
export const clearSky: Weather = { clouds: false, wind: false, rain: false };

export function weatherPainter(canvas: HTMLCanvasElement, map: GLMap) {
  const ctx = canvas.getContext("2d")!;
  let previous = -Infinity,
    previousKey = "";
  return (weather: Weather, t: number) => {
    const w = canvas.clientWidth,
      h = canvas.clientHeight;
    const key = JSON.stringify([
      weather,
      w,
      h,
      map.getCenter(),
      map.getZoom(),
      map.getPitch(),
      map.getBearing(),
      map.getCenterElevation(),
    ]);
    if (
      key === previousKey &&
      (t === previous || (!weather.wind && Math.abs(t - previous) < 4))
    )
      return;
    previousKey = key;
    previous = t;
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    ctx.clearRect(0, 0, w, h);
    if (!weather.clouds && !weather.rain && !weather.wind) return;
    // Sample on screen and unproject to keep each cell tied to the ground during camera moves.
    const stride = 54;
    for (let px = -stride; px < w + stride; px += stride)
      for (let py = -stride; py < h + stride; py += stride) {
        const ll = map.transform.screenPointToLocation(new Point(px, py)),
          x = ll.lng,
          y = merc(ll.lat);
        const { cover, rain, angle } = field(x, y, t);
        const granule = 0.84 + 0.16 * Math.sin(x * 23 + y * 11 - t * 0.006);
        if (weather.clouds || weather.rain) {
          const wet = weather.rain && rain > 0.03;
          const alpha = wet
            ? rain * 0.46
            : weather.clouds
              ? cover * cover * 0.27
              : 0;
          if (alpha > 0.01) {
            const shade = wet
              ? rain > 0.78
                ? "71,210,183"
                : "68,150,255"
              : "210,224,238";
            const g = ctx.createRadialGradient(px, py, 0, px, py, stride * 1.6);
            g.addColorStop(0, "rgba(" + shade + "," + alpha * granule + ")");
            g.addColorStop(1, "rgba(" + shade + ",0)");
            ctx.fillStyle = g;
            ctx.fillRect(
              px - stride * 1.6,
              py - stride * 1.6,
              stride * 3.2,
              stride * 3.2,
            );
          }
        }
        if (weather.wind) {
          const dir = angle + map.getBearing() * rad;
          const a = Math.atan2(
            -Math.sin(dir) * Math.cos(map.getPitch() * rad),
            Math.cos(dir),
          );
          const phase =
            (t * 0.048 + Math.abs(Math.sin(px * 179 + py * 811) * 13)) % 1;
          ctx.save();
          ctx.translate(px, py);
          ctx.rotate(a);
          ctx.translate(phase * 34 - 17, 0);
          ctx.globalAlpha = Math.sin(Math.PI * phase) * 0.86;
          ctx.strokeStyle = "#c1fbff";
          ctx.lineWidth = 1.35;
          ctx.beginPath();
          ctx.moveTo(-12, 0);
          ctx.lineTo(7, 0);
          ctx.lineTo(3, -3);
          ctx.moveTo(7, 0);
          ctx.lineTo(3, 3);
          ctx.stroke();
          ctx.restore();
        }
      }
  };
}
