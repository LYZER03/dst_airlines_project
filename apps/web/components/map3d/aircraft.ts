import * as T from "three";
import type { CustomLayerInterface, Map as GLMap } from "maplibre-gl";
import { inv, rad, snapshot } from "../../lib/flights";
import type { MapProps } from "../../hooks/useFlightMap";

// Original narrow-body model, in metres. +Y up, nose along -Z, starboard +X.
function airliner() {
  const plane = new T.Group();
  const skin = new T.MeshStandardMaterial({
    color: 0xe9f0f8,
    metalness: 0.18,
    roughness: 0.48,
  });
  const metal = new T.MeshStandardMaterial({
    color: 0x9caec2,
    metalness: 0.38,
  });
  const livery = new T.MeshStandardMaterial({ color: 0x1558aa });
  const glass = new T.MeshStandardMaterial({ color: 0x101b30 });
  function mesh(g: T.BufferGeometry, m: T.Material, x = 0, y = 0, z = 0) {
    const part = new T.Mesh(g, m);
    part.position.set(x, y, z);
    plane.add(part);
    return part;
  }
  function oval(
    x: number,
    y: number,
    z: number,
    a: number,
    b: number,
    c: number,
    m: T.Material,
  ) {
    mesh(new T.SphereGeometry(1, 20, 12), m, x, y, z).scale.set(a, b, c);
  }
  const profile = [
    [0, -19.7],
    [0.52, -19.45],
    [1.23, -18.5],
    [1.78, -16.3],
    [1.94, -14],
    [1.94, 10.4],
    [1.75, 13],
    [1.2, 15.8],
    [0.63, 18.3],
    [0.08, 19.65],
    [0, 19.66],
  ];
  mesh(
    new T.LatheGeometry(
      profile.map(([r, z]) => new T.Vector2(r, z)),
      36,
    ),
    skin,
  ).rotation.x = Math.PI / 2;
  oval(0, 1.14, -17.05, 1.28, 0.48, 1.12, glass);
  function surface(
    points: number[][],
    thick: number,
    y: number,
    m: T.Material,
  ) {
    const shape = new T.Shape(points.map(([x, z]) => new T.Vector2(x, -z)));
    const g = new T.ExtrudeGeometry(shape, {
      depth: thick,
      bevelEnabled: false,
    });
    mesh(g, m, 0, y, 0).rotation.x = -Math.PI / 2;
  }
  for (const s of [-1, 1]) {
    surface(
      [
        [s, -4],
        [s * 17.9, 5.3],
        [s * 18, 6.6],
        [s * 6, 4.24],
        [s, 5.5],
      ],
      0.34,
      -0.6,
      metal,
    );
    surface(
      [
        [s * 1.1, 13],
        [s * 7, 16.9],
        [s * 7, 18],
        [s * 0.55, 16.6],
      ],
      0.21,
      0.45,
      skin,
    );
    mesh(
      new T.BoxGeometry(0.16, 1.65, 1.38),
      livery,
      s * 17.88,
      0.27,
      5.94,
    ).rotation.z = -s * 0.18;
    mesh(new T.BoxGeometry(0.55, 1.8, 3.8), metal, s * 5.7, -1.05, -0.86);
    mesh(
      new T.CylinderGeometry(1.2, 1.05, 3.75, 28),
      skin,
      s * 5.7,
      -2,
      -2.16,
    ).rotation.x = -Math.PI / 2;
    mesh(new T.CircleGeometry(1.03, 26), glass, s * 5.7, -2, -4.04).rotation.y =
      Math.PI;
    oval(s * 5.7, -2, -4.13, 0.26, 0.26, 0.32, metal);
    mesh(new T.BoxGeometry(0.09, 0.31, 23), livery, s * 1.918, 0.16, -1.3);
    oval(
      s * 18,
      0.97,
      5.91,
      0.145,
      0.145,
      0.25,
      new T.MeshBasicMaterial({ color: s === 1 ? 0x37edaa : 0xff4848 }),
    );
  }
  const fin = new T.Shape([
    new T.Vector2(9, 1),
    new T.Vector2(15.8, 7.2),
    new T.Vector2(18, 7.2),
    new T.Vector2(17, 0.6),
  ]);
  mesh(
    new T.ExtrudeGeometry(fin, { depth: 0.38, bevelEnabled: false }),
    livery,
    -0.19,
  ).rotation.y = -Math.PI / 2;
  return plane;
}
export function aircraftLayer(
  map: GLMap,
  props: () => MapProps,
  markers: Map<number, HTMLButtonElement>,
): CustomLayerInterface {
  let renderer: T.WebGLRenderer;
  const camera = new T.Camera(),
    scene = new T.Scene(),
    jet = airliner();
  const sun = new T.DirectionalLight(0xfff8e6, 2.45);
  sun.position.set(-6, 10, 5);
  scene.add(jet, sun, new T.HemisphereLight(0xe4f6ff, 0xa0bdd8, 1.7));
  const matrix = new T.Matrix4(),
    local = new T.Matrix4(),
    origin = new T.Vector4();
  return {
    id: "aircraft-3d",
    type: "custom",
    renderingMode: "3d",
    onAdd(_, gl) {
      renderer = new T.WebGLRenderer({
        canvas: map.getCanvas(),
        context: gl as WebGL2RenderingContext,
        antialias: true,
      });
      renderer.autoClear = false;
    },
    render(_, options) {
      const p = props(),
        z = map.getZoom(),
        canvas = map.getCanvas();
      const w = canvas.clientWidth,
        h = canvas.clientHeight;
      const close = z >= 7;
      matrix.fromArray(options.defaultProjectionData.mainMatrix);
      let first = true;
      for (const f of p.flights) {
        const el = markers.get(f.id);
        if (!el) continue;
        const a = snapshot(f, p.time.current),
          lat = inv(a.pos[1]);
        const ll: [number, number] = [a.pos[0], lat];
        const altitude = a.altitude * 0.3048;
        local.fromArray(map.transform.getMatrixForModel(ll, altitude));
        camera.projectionMatrix.multiplyMatrices(matrix, local);
        origin.set(0, 0, 0, 1).applyMatrix4(camera.projectionMatrix);
        const x = (w * (1 + origin.x / origin.w)) / 2,
          y = (h * (1 - origin.y / origin.w)) / 2;
        const visible =
          origin.w > 0 && x > -120 && x < w + 120 && y > -120 && y < h + 120;
        el.hidden = !visible;
        if (!visible) continue;
        el.dataset.ready = "";
        el.style.transform =
          "translate3d(" + (x - 21) + "px," + (y - 21) + "px,0)";
        el.style.setProperty("--angle", a.angle - map.getBearing() + "deg");
        el.classList.toggle("model", close);
        if (!close) continue;
        // Keep an identifiable symbol at regional zoom, then approach actual size.
        const mpp = (40075016.69 * Math.cos(lat * rad)) / (512 * 2 ** z);
        const size = Math.min(152, 48 + (z - 7) * 18);
        jet.scale.setScalar(Math.max(1, (mpp * size) / 39));
        jet.rotation.set(
          a.p < 1 / 7 ? 0.065 : a.p > 6 / 7 ? -0.045 : 0,
          -a.angle * rad,
          0,
          "YXZ",
        );
        if (first) {
          renderer.resetState();
          first = false;
        }
        renderer.render(scene, camera);
      }
    },
    onRemove() {
      jet.traverse((o) => {
        if (o instanceof T.Mesh) {
          o.geometry.dispose();
          o.material.dispose();
        }
      });
      renderer?.dispose();
    },
  };
}
