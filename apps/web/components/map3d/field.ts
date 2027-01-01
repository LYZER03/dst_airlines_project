// Analytic fronts in Mercator space. The only clock is simulation time.
export function field(x: number, y: number, t: number) {
  const u = x - t * 0.00024,
    v = y + t * 0.00006;
  const band = Math.sin(u * 0.32 + v * 0.45 + Math.sin(0.36 * v) * 1.8);
  const cell =
    Math.cos(v * 0.73 - u * 0.43) + 0.55 * Math.cos(u * 1.14 + v * 0.81);
  const cover = Math.min(1, Math.max(0, 0.35 + 0.38 * band + 0.27 * cell));
  return {
    cover,
    rain: Math.max(0, (cover - 0.67) * 3),
    angle: 0.46 * Math.sin(u * 0.32 + v * 0.13) + 0.26 * Math.cos(v * 0.42),
  };
}
