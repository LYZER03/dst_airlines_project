// Coordonnées des aéroports en longitude, latitude. Les rotations sont fictives.
export const airports: Record<string, [string, number, number]> = {
  CDG: ["Paris", 2.55, 49.01],
  FCO: ["Rome", 12.25, 41.8],
  MAN: ["Manchester", -2.27, 53.35],
  DUB: ["Dublin", -6.27, 53.42],
  LHR: ["Londres", -0.46, 51.47],
  CPH: ["Copenhague", 12.65, 55.62],
  BOD: ["Bordeaux", -0.72, 44.83],
  AMS: ["Amsterdam", 4.76, 52.31],
  EDI: ["Édimbourg", -3.37, 55.95],
  OSL: ["Oslo", 11.1, 60.2],
  ARN: ["Stockholm", 17.92, 59.65],
  BER: ["Berlin", 13.5, 52.37],
  WAW: ["Varsovie", 20.97, 52.17],
  FRA: ["Francfort", 8.57, 50.03],
  VIE: ["Vienne", 16.57, 48.11],
  PRG: ["Prague", 14.26, 50.1],
  ATH: ["Athènes", 23.94, 37.94],
  BUD: ["Budapest", 19.26, 47.44],
  BCN: ["Barcelone", 2.08, 41.3],
  MAD: ["Madrid", -3.56, 40.5],
  ORY: ["Paris", 2.36, 48.72],
  LIS: ["Lisbonne", -9.14, 38.78],
  AGP: ["Malaga", -4.5, 36.67],
  PMI: ["Palma", 2.74, 39.55],
  NAP: ["Naples", 14.29, 40.89],
  MUC: ["Munich", 11.79, 48.35],
  BRU: ["Bruxelles", 4.48, 50.9],
  LGW: ["Londres", -0.18, 51.15],
  GLA: ["Glasgow", -4.43, 55.87],
  BTS: ["Bratislava", 17.21, 48.17],
};
const carriers: Record<string, [string, string]> = {
  AF: ["Air France", "#112654"],
  EI: ["Aer Lingus", "#008965"],
  TP: ["TAP Air Portugal", "#54950e"],
  BA: ["British Airways", "#16377c"],
  KL: ["KLM", "#159aca"],
  DY: ["Norwegian", "#e2263f"],
  SK: ["SAS", "#1739a9"],
  LO: ["LOT Polish Airlines", "#1d3b84"],
  LH: ["Lufthansa", "#081b40"],
  A3: ["Aegean Airlines", "#104480"],
  W6: ["Wizz Air", "#ca0075"],
  VY: ["Vueling", "#554f39"],
  IB: ["Iberia", "#cf1123"],
  UX: ["Air Europa", "#1472b9"],
  FR: ["Ryanair", "#164083"],
  U2: ["easyJet", "#ff6300"],
  SN: ["Brussels Airlines", "#192966"],
  OS: ["Austrian Airlines", "#d93227"],
};
export const rad = Math.PI / 180;
export const merc = (lat: number) => Math.asinh(Math.tan(lat * rad)) / rad;
export const inv = (y: number) => Math.atan(Math.sinh(y * rad)) / rad;
function vector(apt: string) {
  const [, lon, lat] = airports[apt];
  return [
    Math.cos(lat * rad) * Math.cos(lon * rad),
    Math.cos(lat * rad) * Math.sin(lon * rad),
    Math.sin(lat * rad),
  ];
}
type Route = [string, string, string, number, number, number, number];
export type Point = [number, number];
export function riskLevel(risk: number) {
  return risk < 30 ? 1 : risk < 65 ? 2 : 3;
}
function makeFlight(
  [no, from, to, start, alt, speed, risk]: Route,
  id: number,
) {
  const a = vector(from),
    b = vector(to),
    angle = Math.acos(a.reduce((s, v, i) => s + v * b[i], 0));
  const [airline, color] = carriers[no.slice(0, 2)];
  function position(t: number): Point {
    const [x, y, z] = a.map(
      (v, i) => v * Math.sin(angle * (1 - t)) + b[i] * Math.sin(angle * t),
    );
    return [
      Math.atan2(y, x) / rad,
      merc(Math.atan2(z, Math.hypot(x, y)) / rad),
    ];
  }
  const duration = ((angle * 6371) / speed) * 3600;
  return {
    id,
    no,
    from,
    to,
    start,
    alt,
    speed,
    risk,
    airline,
    color,
    position,
    duration,
    status: riskLevel(risk),
    search: [no, airline, from, to, airports[from][0], airports[to][0]].join(
      " ",
    ),
  };
}
const routes: Route[] = [
  ["AF1504", "CDG", "FCO", 0.415, 35000, 842, 42],
  ["EI3326", "DUB", "MAN", 0.26, 17400, 570, 13],
  ["TP1359", "LGW", "LIS", 0.34, 37000, 836, 9],
  ["BA816", "LHR", "CPH", 0.48, 33000, 824, 72],
  ["KL1441", "AMS", "BOD", 0.2, 29400, 772, 17],
  ["DY1355", "MAN", "OSL", 0.37, 35000, 845, 38],
  ["SK2679", "ARN", "BER", 0.53, 32000, 801, 11],
  ["LO383", "WAW", "FRA", 0.38, 34000, 820, 49],
  ["LH1238", "FRA", "VIE", 0.5, 29000, 782, 21],
  ["A3867", "PRG", "ATH", 0.43, 35000, 863, 81],
  ["W62442", "ATH", "BUD", 0.28, 36000, 839, 8],
  ["VY6101", "FCO", "BCN", 0.57, 32000, 802, 19],
  ["IB571", "MAD", "ORY", 0.44, 36000, 810, 76],
  ["UX1150", "LIS", "MAD", 0.28, 27000, 689, 34],
  ["FR5678", "AGP", "PMI", 0.56, 30000, 773, 14],
  ["U24145", "NAP", "MUC", 0.44, 33000, 786, 54],
  ["SN2587", "BRU", "BER", 0.53, 31000, 790, 23],
  ["W62467", "BUD", "WAW", 0.47, 28000, 723, 16],
];
export const flights = routes.map(makeFlight);
export type Flight = (typeof flights)[number];
export const countries: [string, number, number, number?][] = [
  ["FRANCE", 1.85, 46.7],
  ["ESPAGNE", -3.15, 39.36],
  ["PORTUGAL", -8.3, 40.6, -77],
  ["ALLEMAGNE", 10.22, 51.1],
  ["ROYAUME-UNI", -2.4, 54.44],
  ["IRLANDE", -8.6, 52.48],
  ["ITALIE", 12.9, 43.32, 39],
  ["POLOGNE", 19.1, 51.38],
  ["AUTRICHE", 14.3, 47.42],
  ["SUISSE", 8.04, 46.64],
  ["BELGIQUE", 4.56, 50.31],
  ["PAYS-BAS", 5.5, 52.87],
  ["TCHÉQUIE", 15.74, 49.46],
  ["HONGRIE", 19.65, 46.74],
  ["CROATIE", 16.55, 45.42],
  ["SUÈDE", 15.45, 58.77],
  ["NORVÈGE", 8.52, 60.78],
  ["DANEMARK", 9.4, 56.12],
  ["ROUMANIE", 25, 46.1],
  ["SLOVAQUIE", 19.52, 48.84],
  ["SERBIE", 20.8, 43.65],
  ["GRÈCE", 22.1, 39.56],
  ["BULGARIE", 25.35, 42.57],
  ["UKRAINE", 30.54, 48.94],
  ["TURQUIE", 34.1, 39.6],
  ["TUNISIE", 9.61, 34.53],
  ["ALGÉRIE", 3.4, 33.96],
  ["MAROC", -6, 32.45],
  ["FINLANDE", 26, 63.4],
  ["LITUANIE", 23.5, 55.54],
  ["LETTONIE", 25.35, 56.6],
  ["ESTONIE", 25, 58.69],
  ["BIÉLORUSSIE", 28, 53.18],
  ["RUSSIE", 40, 55],
  ["ISLANDE", -18, 65],
  ["BOSNIE", 17.85, 44.23],
  ["ALBANIE", 20, 40.46],
  ["SLOVÉNIE", 14.85, 46.25],
];
export const cities: [string, number, number][] = [
  ["Paris", 2.35, 48.86],
  ["Rome", 12.5, 41.9],
  ["Londres", -0.12, 51.5],
  ["Madrid", -3.7, 40.42],
  ["Berlin", 13.4, 52.52],
  ["Lisbonne", -9.14, 38.72],
  ["Dublin", -6.26, 53.35],
  ["Amsterdam", 4.9, 52.37],
  ["Vienne", 16.37, 48.21],
  ["Varsovie", 21.01, 52.23],
  ["Barcelone", 2.17, 41.38],
  ["Milan", 9.19, 45.46],
  ["Prague", 14.42, 50.08],
  ["Bruxelles", 4.35, 50.85],
  ["Athènes", 23.73, 37.98],
  ["Budapest", 19.04, 47.5],
  ["Copenhague", 12.57, 55.68],
  ["Zurich", 8.54, 47.38],
  ["Munich", 11.58, 48.14],
  ["Oslo", 10.75, 59.91],
  ["Stockholm", 18.07, 59.33],
  ["Édimbourg", -3.19, 55.95],
  ["Bucarest", 26.1, 44.44],
  ["Belgrade", 20.45, 44.81],
  ["Bordeaux", -0.58, 44.84],
  ["Marseille", 5.37, 43.3],
  ["Lyon", 4.83, 45.76],
  ["Hambourg", 9.99, 53.55],
  ["Manchester", -2.24, 53.48],
  ["Francfort", 8.68, 50.11],
  ["Valence", -0.38, 39.47],
  ["Séville", -5.99, 37.39],
  ["Sofia", 23.32, 42.7],
  ["Zagreb", 15.98, 45.81],
  ["Naples", 14.27, 40.85],
  ["Istanbul", 28.98, 41],
  ["Tunis", 10.18, 36.8],
  ["Alger", 3.06, 36.75],
  ["Kiev", 30.52, 50.45],
  ["Riga", 24.11, 56.95],
  ["Helsinki", 24.94, 60.17],
  ["Minsk", 27.56, 53.9],
  ["Vilnius", 25.28, 54.69],
  ["Tallinn", 24.75, 59.43],
  ["Toulouse", 1.44, 43.6],
  ["Porto", -8.61, 41.15],
  ["Birmingham", -1.89, 52.48],
  ["Nice", 7.26, 43.71],
  ["Sarajevo", 18.4, 43.86],
  ["Glasgow", -4.26, 55.86],
  ["Cologne", 6.96, 50.94],
  ["Cracovie", 19.94, 50.06],
  ["Palerme", 13.36, 38.11],
  ["Nantes", -1.55, 47.22],
  ["Hanovre", 9.73, 52.37],
  ["Genève", 6.14, 46.2],
  ["Düsseldorf", 6.77, 51.23],
  ["Leipzig", 12.37, 51.34],
  ["Stuttgart", 9.18, 48.78],
  ["Bologne", 11.34, 44.49],
  ["Venise", 12.33, 45.44],
  ["Bratislava", 17.11, 48.15],
  ["Saragosse", -0.88, 41.65],
  ["Bilbao", -2.93, 43.26],
  ["Turin", 7.68, 45.07],
  ["Belfast", -5.93, 54.6],
  ["Lille", 3.06, 50.63],
  ["Cagliari", 9.12, 39.22],
  ["Brest", -4.49, 48.39],
  ["Strasbourg", 7.75, 48.58],
  ["Ljubljana", 14.51, 46.06],
  ["Liverpool", -2.99, 53.41],
  ["Berne", 7.45, 46.95],
  ["Rotterdam", 4.48, 51.92],
  ["Gênes", 8.95, 44.4],
  ["Florence", 11.25, 43.77],
  ["Bâle", 7.59, 47.56],
  ["Grenoble", 5.73, 45.19],
  ["Luxembourg", 6.13, 49.61],
  ["Reims", 4.03, 49.25],
  ["Dijon", 5.04, 47.32],
  ["Montpellier", 3.87, 43.61],
  ["Aéroport de Palma", 2.74, 39.55],
];
export const labels = [
  "Tous les vols",
  "À l’heure",
  "Risque modéré",
  "Retard élevé",
];
export const colors = ["", "var(--green)", "var(--orange)", "var(--red)"];
export type Preferences = {
  places: boolean;
  terrain: boolean;
  numbers: boolean;
  altunit: string;
  spdunit: string;
};
export const defaults: Preferences = {
  places: true,
  terrain: true,
  numbers: false,
  altunit: "ft",
  spdunit: "km/h",
};
export function snapshot(f: Flight, elapsed: number) {
  const p = (f.start + elapsed / f.duration) % 1;
  const pos = f.position(p),
    next = f.position(p + 0.0001);
  const angle =
    (Math.atan2(next[0] - pos[0], next[1] - pos[1]) / rad + 360) % 360;
  return {
    ...f,
    p,
    pos,
    angle,
    altitude: f.alt * Math.min(1, Math.min(p, 1 - p) * 7),
  };
}
export type Aircraft = ReturnType<typeof snapshot>;
export function matches(f: Flight, query: string) {
  const normalize = (s: string) =>
    s
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[^a-z0-9]/g, "");
  return normalize(f.search).includes(normalize(query));
}
export function utc(ms: number, seconds = false) {
  return new Date(ms).toISOString().slice(11, seconds ? 19 : 16);
}
