import type { StyleSpecification } from "maplibre-gl";

// The primary map and the hillshade need separate DEM caches at different zooms.
export function flightStyle(): StyleSpecification {
  const dem = {
    type: "raster-dem" as const,
    tiles: [
      "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png",
    ],
    encoding: "terrarium" as const,
    tileSize: 256,
    maxzoom: 13,
    attribution:
      '<a href="https://github.com/tilezen/joerd/blob/master/docs/attribution.md">Terrain Tiles</a>',
  };
  return {
    version: 8,
    glyphs: "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
    sources: {
      world: { type: "vector", url: "https://tiles.openfreemap.org/planet" },
      relief: dem,
      shade: { ...dem },
      legs: {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      },
    },
    layers: [
      {
        id: "land",
        type: "background",
        paint: { "background-color": "#192a39" },
      },
      {
        id: "forest",
        source: "world",
        "source-layer": "landcover",
        type: "fill",
        filter: ["==", "class", "wood"],
        paint: { "fill-color": "#14343a", "fill-opacity": 0.55 },
      },
      {
        id: "urban",
        source: "world",
        "source-layer": "landuse",
        type: "fill",
        minzoom: 6,
        paint: { "fill-color": "#3a4855", "fill-opacity": 0.44 },
      },
      {
        id: "shade",
        type: "hillshade",
        source: "shade",
        paint: {
          "hillshade-shadow-color": "#010918",
          "hillshade-highlight-color": "#829caf",
          "hillshade-accent-color": "#364f60",
          "hillshade-exaggeration": 0.54,
        },
      },
      {
        id: "water",
        source: "world",
        "source-layer": "water",
        type: "fill",
        paint: { "fill-color": "#081626" },
      },
      {
        id: "roads",
        source: "world",
        "source-layer": "transportation",
        type: "line",
        minzoom: 6,
        paint: {
          "line-width": ["interpolate", ["linear"], ["zoom"], 6, 0.3, 16, 2.4],
          "line-color": "#8794a2",
          "line-opacity": 0.38,
        },
      },
      {
        id: "borders",
        source: "world",
        "source-layer": "boundary",
        type: "line",
        filter: ["<=", "admin_level", 2],
        paint: {
          "line-color": "#8696ad",
          "line-opacity": 0.58,
          "line-width": 1,
        },
      },
      {
        id: "airfields",
        source: "world",
        "source-layer": "aeroway",
        type: "line",
        minzoom: 9,
        paint: {
          "line-color": "#9dabad",
          "line-width": ["interpolate", ["linear"], ["zoom"], 9, 1, 16, 14],
        },
      },
      {
        id: "buildings",
        type: "fill-extrusion",
        source: "world",
        "source-layer": "building",
        minzoom: 13,
        filter: ["!=", ["get", "hide_3d"], true],
        paint: {
          "fill-extrusion-color": [
            "interpolate",
            ["linear"],
            ["coalesce", ["get", "render_height"], 8],
            0,
            "#455466",
            40,
            "#76899a",
            150,
            "#a8b7c3",
          ],
          "fill-extrusion-height": ["coalesce", ["get", "render_height"], 8],
          "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0],
          "fill-extrusion-opacity": 0.95,
        },
      },
      {
        id: "places",
        source: "world",
        "source-layer": "place",
        type: "symbol",
        filter: ["in", "class", "country", "city", "town", "village"],
        layout: {
          "text-field": [
            "coalesce",
            ["get", "name:fr"],
            ["get", "name:latin"],
            ["get", "name"],
          ],
          "symbol-sort-key": ["coalesce", ["get", "rank"], 20],
          "text-font": ["Noto Sans Regular"],
          "text-padding": 14,
          "text-size": ["match", ["get", "class"], "country", 15, 12],
        },
        paint: {
          "text-color": "#c3d0db",
          "text-halo-color": "#0e1929",
          "text-halo-width": 1.6,
        },
      },
      {
        id: "flown",
        type: "line",
        source: "legs",
        filter: ["==", "part", "past"],
        paint: { "line-color": "#67bcff", "line-width": 2.5 },
      },
      {
        id: "planned",
        type: "line",
        source: "legs",
        filter: ["==", "part", "next"],
        paint: {
          "line-color": "#e4f3fc",
          "line-width": 1.75,
          "line-dasharray": [3, 3],
        },
      },
    ],
  };
}
