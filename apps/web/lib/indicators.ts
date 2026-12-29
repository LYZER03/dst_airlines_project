import type { ApiClient, DailyStats, Period } from "./api";

const integer = new Intl.NumberFormat("fr-FR");
const percent = new Intl.NumberFormat("fr-FR", {
  style: "percent", maximumFractionDigits: 1,
});
const minutes = new Intl.NumberFormat("fr-FR", {
  maximumFractionDigits: 1, signDisplay: "exceptZero",
});

export const count = (n: number) => integer.format(n);
export const rate = (n: number | null) => n === null ? "—" : percent.format(n);
export const delay = (n: number | null) =>
  n === null ? "—" : minutes.format(n) + " min";

export async function readDays(
  api: Pick<ApiClient, "daily">, period: Period, signal: AbortSignal,
) {
  const rows: DailyStats[] = [];
  // Jusqu'à deux lignes par date AF-KLM en 2026, limite API de 500.
  let expected: number | undefined;
  do {
    signal.throwIfAborted();
    const page = await api.daily({ ...period, limit: 500, offset: rows.length }, signal);
    expected ??= page.total;
    if (!Number.isInteger(expected) || expected < 0 || expected > 730 ||
        page.total !== expected || page.offset !== rows.length ||
        rows.length + page.data.length > expected ||
        (!page.data.length && rows.length < expected)) {
      throw new Error("Pagination journalière incohérente");
    }
    rows.push(...page.data);
  } while (rows.length < expected);
  return rows;
}
