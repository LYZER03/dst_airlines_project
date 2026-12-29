// Une instance par session navigateur. Aucun jeton dans le stockage Web.
export type Direction = "arrival" | "departure";
export type Period = { date_from?: string; date_to?: string; direction?: Direction };
type Paging = { limit?: number; offset?: number };
type Airports = { departure_airport?: string; arrival_airport?: string };
type FlightQuery = Period & Paging & Airports & {
  flight_number?: string;
  is_eligible?: boolean;
  is_delayed?: boolean;
};
export type Page<T> = Required<Paging> & { total: number; data: T[] };
export type Movement = {
  movement_id: number;
  target_date: string;
  direction: Direction;
  flight_id: string;
  airline: string | null;
  flight_number: string | null;
  departure_airport: string | null;
  arrival_airport: string | null;
  aircraft_type: string | null;
  scheduled_utc: string | null;
  actual_utc: string | null;
  delay_minutes: number | null;
  is_delayed: boolean | null;
  is_eligible: boolean;
  exclusion_reason: string | null;
};
type Metric = "temperature_2m" | "precipitation" | "wind_speed_10m" |
  "wind_gusts_10m" | "weather_code" | "snowfall" | "cloud_cover" |
  "cloud_cover_low" | "relative_humidity_2m" | "visibility";
export type Observation = {
  scheduled_hour_utc: string | null;
  weather_status: "complete" | "partial" | "missing" | "no_schedule";
  weather_missing: string[];
  weather: Record<Metric, number | null>;
};
export type WeatherReport = {
  airport: "CDG"; timezone: "UTC"; day: string;
  units: Record<Metric, string>; data: Observation[];
};
export type MovementDetail = Movement & {
  runway_utc: string | null;
  weather_observation: Observation;
  opensky_match_status: string;
  opensky_import_status: string;
  callsign: string | null;
  icao24: string | null;
};
type DelayStats = {
  eligible_movements: number;
  delayed_movements: number;
  delay_rate: number | null;
  avg_delay_minutes: number | null;
};
type DailyKey = { target_date: string; direction: Direction };
export type Overview = DelayStats & { total_movements: number; cancelled_movements: number };
export type DailyStats = Overview & DailyKey;
export type RouteStats = DelayStats & DailyKey & Required<Airports> & {
  median_delay_minutes: number;
};
export type Traffic = {
  scheduled_hour_utc: string; direction: Direction; scheduled_movements: number;
};
export type ModelInfo = {
  classifier: string; regressor: string; feature_version: string;
  history_mode: "strict" | "simulated"; horizon_minutes: number;
};
export type PredictionInput = {
  direction: Direction;
  departure_airport: string | null;
  arrival_airport: string | null;
  scheduled_utc: string;
  decision_utc: string;
  prior_route_flights: number | null;
  prior_route_avg_delay_minutes: number | null;
  prior_route_delay_rate: number | null;
};
export type Prediction = {
  is_delayed_prediction: boolean;
  delay_probability: number;
  predicted_delay_minutes: number;
  model: ModelInfo;
};
export type Profile = { email: string; role: string };

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function query(params: object) {
  const values = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value != null && value !== "") values.set(key, String(value));
  }
  return values.size ? "?" + values.toString() : "";
}

const errors: Record<number, string> = {
  401: "Session absente ou expirée.",
  403: "Accès refusé.",
  404: "Ressource introuvable.",
  422: "Paramètres invalides. Vérifiez les valeurs saisies.",
  429: "Trop de tentatives. Réessayez plus tard.",
  503: "Service temporairement indisponible.",
};

export function createApi(
  onSessionEnd: () => void = () => {},
  send: typeof fetch = fetch,
) {
  let token = "";
  let generation = 0;
  function logout() {
    generation++;
    const active = Boolean(token);
    token = "";
    if (active) onSessionEnd();
  }

  async function request<T>(
    path: string, signal?: AbortSignal, body?: object,
  ): Promise<T> {
    signal?.throwIfAborted();
    const login = path === "/login";
    const current = generation;
    if (!login && !token) throw new ApiError(401, errors[401]);
    const headers = new Headers({ Accept: "application/json" });
    if (!login) headers.set("Authorization", "Bearer " + token);
    if (body) headers.set("Content-Type", "application/json");
    const prefix = path === "/v2/predict" || path === "/v2/model/info"
      ? "/api/prediction" : "/api/backend";
    const timeout = AbortSignal.timeout(20000);
    try {
      const response = await send(prefix + path, {
        method: body ? "POST" : "GET",
        headers,
        body: body ? JSON.stringify(body) : undefined,
        signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
        cache: "no-store",
        credentials: "omit",
        redirect: "error",
        mode: "same-origin",
      });
      if (current !== generation) throw new DOMException("Session modifiée", "AbortError");
      signal?.throwIfAborted();
      if (!response.ok) {
        const status = response.status;
        if (login && (status === 404 || status === 405)) {
          throw new ApiError(status, "Connexion inaccessible. Vérifiez le routage du backend.");
        }
        if (!login && status === 401) logout();
        throw new ApiError(status, login && status === 401
          ? "Identifiants incorrects."
          : errors[status] ?? "Erreur du service.");
      }
      const result = await response.json();
      if (current !== generation) throw new DOMException("Session modifiée", "AbortError");
      signal?.throwIfAborted();
      return result as T;
    } catch (error) {
      if (error instanceof ApiError || signal?.aborted ||
          (error instanceof DOMException && error.name === "AbortError")) throw error;
      if (timeout.aborted) throw new ApiError(408, "Délai dépassé.");
      if (error instanceof SyntaxError) throw new ApiError(502, "Réponse JSON invalide.");
      throw new ApiError(0, "Connexion au service impossible.");
    }
  }

  return {
    logout,
    async login(email: string, password: string, signal?: AbortSignal): Promise<Profile> {
      signal?.throwIfAborted();
      logout();
      const current = generation;
      const result = await request<{ access_token: string; token_type: string; role: string }>(
        "/login", signal, { email: email.trim(), password },
      );
      if (current !== generation) throw new DOMException("Session modifiée", "AbortError");
      if (result?.token_type !== "bearer" || typeof result.access_token !== "string" ||
          !/^[-A-Za-z0-9_]+\.[-A-Za-z0-9_]+\.[-A-Za-z0-9_]+$/.test(result.access_token) ||
          typeof result.role !== "string") {
        throw new ApiError(502, "Réponse de connexion invalide.");
      }
      signal?.throwIfAborted();
      token = result.access_token;
      return { email: email.trim(), role: result.role };
    },
    me: (signal?: AbortSignal) => request<Profile>("/users/me", signal),
    flights: (filters: FlightQuery = {}, signal?: AbortSignal) =>
      request<Page<Movement>>("/v2/flights" + query(filters), signal),
    flight(id: number, signal?: AbortSignal) {
      if (!Number.isSafeInteger(id) || id < 1) throw new RangeError("Identifiant invalide");
      return request<MovementDetail>("/v2/flights/" + id, signal);
    },
    overview: (filters: Period = {}, signal?: AbortSignal) =>
      request<Overview>("/v2/stats/overview" + query(filters), signal),
    daily: (filters: Period & Paging = {}, signal?: AbortSignal) =>
      request<Page<DailyStats>>("/v2/stats/daily" + query(filters), signal),
    routes: (filters: Period & Paging & Airports = {}, signal?: AbortSignal) =>
      request<Page<RouteStats>>("/v2/stats/routes" + query(filters), signal),
    traffic: (filters: Period & Paging = {}, signal?: AbortSignal) =>
      request<Page<Traffic>>("/v2/stats/traffic" + query(filters), signal),
    weather: (day: string, hour?: number, signal?: AbortSignal) =>
      request<WeatherReport>("/v2/weather" + query({ day, hour }), signal),
    modelInfo: (signal?: AbortSignal) => request<ModelInfo>("/v2/model/info", signal),
    predict: (input: PredictionInput, signal?: AbortSignal) =>
      request<Prediction>("/v2/predict", signal, input),
  };
}
export type ApiClient = ReturnType<typeof createApi>;
