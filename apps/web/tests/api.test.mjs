import test from "node:test";
import assert from "node:assert/strict";
import { createApi } from "../lib/api.ts";

const login = { access_token: "mock.payload.signature", token_type: "bearer", role: "user" };
function fixture(handler = () => Response.json({})) {
  const calls = [];
  let ended = 0;
  const api = createApi(() => ended++, async (path, init) => {
    calls.push({ path, ...init });
    if (path === "/api/backend/login") return Response.json(login);
    return handler(path, init);
  });
  return { api, calls, ended: () => ended };
}
const connect = (api) => api.login("test@example.invalid", "TestOnly1");

test("aucun envoi sans session, JWT en mémoire puis déconnexion", async () => {
  const { api, calls, ended } = fixture();
  await assert.rejects(api.me(), { status: 401 });
  assert.equal(calls.length, 0);
  assert.deepEqual(await connect(api), { email: "test@example.invalid", role: "user" });
  assert.equal(calls[0].headers.has("Authorization"), false);
  await api.me();
  assert.equal(calls[1].headers.get("Authorization"), "Bearer " + login.access_token);
  assert.equal(calls[1].redirect, "error");
  api.logout();
  await assert.rejects(api.overview(), { status: 401 });
  assert.equal(ended(), 1);
  assert.equal(calls.length, 2);
});

test("les neuf routes V2 conservent les filtres false et zéro", async () => {
  const { api, calls } = fixture();
  await connect(api);
  await api.flights({ is_delayed: false, offset: 0 });
  await api.flight(42);
  await api.overview();
  await api.daily();
  await api.routes();
  await api.traffic();
  await api.weather("2026-07-01", 0);
  await api.modelInfo();
  await api.predict({ direction: "arrival" });
  assert.deepEqual(calls.slice(1).map((c) => c.path), [
    "/api/backend/v2/flights?is_delayed=false&offset=0",
    "/api/backend/v2/flights/42",
    "/api/backend/v2/stats/overview",
    "/api/backend/v2/stats/daily",
    "/api/backend/v2/stats/routes",
    "/api/backend/v2/stats/traffic",
    "/api/backend/v2/weather?day=2026-07-01&hour=0",
    "/api/prediction/v2/model/info",
    "/api/prediction/v2/predict",
  ]);
  assert.equal(calls.at(-1).method, "POST");
  assert.equal(JSON.parse(calls.at(-1).body).direction, "arrival");
});

test("401 termine la session, 503 la conserve", async () => {
  let status = 503;
  const { api, ended } = fixture(() => new Response(null, { status }));
  await connect(api);
  await assert.rejects(api.daily(), { status: 503 });
  assert.equal(ended(), 0);
  status = 401;
  await assert.rejects(api.daily(), { status: 401 });
  assert.equal(ended(), 1);
});

test("un ancien 401 ne déconnecte pas la nouvelle session", async () => {
  const pending = Promise.withResolvers();
  const { api } = fixture((path) =>
    path.endsWith("/daily") ? pending.promise : Response.json({ role: "user" }),
  );
  await connect(api);
  const old = api.daily();
  await connect(api);
  pending.resolve(new Response(null, { status: 401 }));
  await assert.rejects(old, { name: "AbortError" });
  assert.equal((await api.me()).role, "user");
});

test("une connexion interrompue ne rétablit pas la session", async () => {
  const pending = Promise.withResolvers();
  const api = createApi(undefined, () => pending.promise);
  const attempt = connect(api);
  api.logout();
  pending.resolve(Response.json(login));
  await assert.rejects(attempt, { name: "AbortError" });
  await assert.rejects(api.me(), { status: 401 });
});

test("une réponse de connexion incomplète ne crée aucune session", async () => {
  const api = createApi(undefined, async () => Response.json({ role: "user" }));
  await assert.rejects(connect(api), { status: 502 });
  await assert.rejects(api.me(), { status: 401 });
});

test("une requête annulée ne ferme pas la session sur un 401 tardif", async () => {
  const pending = Promise.withResolvers();
  const { api, ended } = fixture((path) =>
    path.endsWith("/daily") ? pending.promise : Response.json({ role: "user" }),
  );
  await connect(api);
  const controller = new AbortController();
  const request = api.daily({}, controller.signal);
  controller.abort();
  pending.resolve(new Response(null, { status: 401 }));
  await assert.rejects(request, { name: "AbortError" });
  assert.equal(ended(), 0);
  assert.equal((await api.me()).role, "user");
});

test("une connexion déjà annulée conserve la session active", async () => {
  const { api, ended, calls } = fixture();
  await connect(api);
  await assert.rejects(api.login("test@example.invalid", "TestOnly1", AbortSignal.abort()),
    { name: "AbortError" });
  assert.equal(ended(), 0);
  assert.equal(calls.length, 1);
});

test("une route de connexion absente signale le routage", async () => {
  for (const status of [404, 405]) {
    const api = createApi(undefined, async () => new Response(null, { status }));
    await assert.rejects(connect(api), /routage/);
  }
});
