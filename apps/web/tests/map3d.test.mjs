import test from "node:test";
import assert from "node:assert/strict";
import { field } from "../components/map3d/field.ts";
import { flightStyle } from "../components/map3d/style.ts";

test("Weather is repeatable at the same simulation time and evolves on resume", () => {
  const paused = field(2.55, 56.4, 120);
  assert.notDeepEqual(paused, field(2.55, 56.4, 720));
  assert.deepEqual(paused, field(2.55, 56.4, 120));
});
test("Rain occurs only in dense cloud zones and intensity stays normalized", () => {
  let dry = false,
    wet = false;
  for (let x = -15; x <= 30; x++)
    for (let y = 35; y < 80; y++) {
      const { rain, cover } = field(x, y, 600);
      assert.ok(cover >= 0 && cover <= 1 && rain >= 0 && rain <= 1);
      if (rain > 0) {
        wet = true;
        assert.ok(cover > 0.67);
      } else dry = true;
    }
  assert.ok(wet && dry);
});
test("Terrain and hillshade use independent DEMs and buildings appear at street level", () => {
  const style = flightStyle();
  assert.equal(style.sources.relief.encoding, "terrarium");
  assert.notEqual(style.sources.relief, style.sources.shade);
  const buildings = style.layers.find((l) => l.id === "buildings");
  assert.equal(buildings.type, "fill-extrusion");
  assert.equal(buildings.minzoom, 13);
});
