import type { ApiClient, Direction, RouteStats } from "./api";

export async function readRoutes(
  api: Pick<ApiClient, "routes">, day: string, direction: Direction, signal: AbortSignal,
) {
  const rows: RouteStats[] = [];
  const keys = new Set<string>();
  let total: number | undefined;
  do {
    signal.throwIfAborted();
    const page = await api.routes({
      date_from: day, date_to: day, direction, limit: 500, offset: rows.length,
    }, signal);
    total ??= page.total;
    if (!Number.isSafeInteger(total) || total < 0 || total !== page.total ||
        page.offset !== rows.length || rows.length + page.data.length > total ||
        (!page.data.length && rows.length < total)) {
      throw new Error("Pagination incohérente");
    }
    for (const row of page.data) {
      const key = otherAirport(row);
      const hub = direction === "arrival" ? row.arrival_airport : row.departure_airport;
      if (row.target_date !== day || row.direction !== direction || hub !== "CDG" ||
          keys.has(key) || !row.eligible_movements) throw new Error("Trajet incohérent");
      keys.add(key);
      rows.push(row);
    }
  } while (rows.length < total);
  return rows.sort((a, b) => b.eligible_movements - a.eligible_movements ||
    otherAirport(a).localeCompare(otherAirport(b)));
}

export function otherAirport(row: RouteStats) {
  return row.direction === "arrival" ? row.departure_airport : row.arrival_airport;
}
