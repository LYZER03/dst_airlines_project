import type { Map as GLMap } from "maplibre-gl";
import { paintBase } from "../../lib/cartography";
import { defaults, merc } from "../../lib/flights";

// Local Natural Earth backdrop keeps the overview legible during tile loading.
export async function overview(map: GLMap, signal: AbortSignal) {
  const relief = new Image();
  relief.src = "/relief.webp";
  const [data] = await Promise.all([
    fetch("/map.json", { signal }).then((r) => r.json()),
    relief.decode().catch(() => undefined),
  ]);
  if (signal.aborted) return;
  const canvas = document.createElement("canvas");
  const scale = 18;
  const north = merc(75),
    south = merc(14);
  canvas.width = 130 * scale;
  canvas.height = Math.round((north - south) * scale);
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  paintBase(
    ctx,
    {
      width: canvas.width,
      height: canvas.height,
      cx: -48,
      cy: north,
      scale,
      originX: 0,
      originY: 0,
    },
    {
      land: new Path2D(data.land),
      borders: new Path2D(data.borders),
      lakes: new Path2D(data.lakes),
    },
    relief,
    { ...defaults, places: false },
    [],
  );
  map.addSource("europe", {
    type: "canvas",
    canvas,
    coordinates: [
      [-48, 75],
      [82, 75],
      [82, 14],
      [-48, 14],
    ],
    animate: false,
  });
  map.addLayer(
    {
      id: "overview",
      type: "raster",
      source: "europe",
      maxzoom: 7,
      paint: {
        "raster-opacity": ["interpolate", ["linear"], ["zoom"], 5, 1, 7, 0],
      },
    },
    "forest",
  );
}
