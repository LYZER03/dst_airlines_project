import type { Metadata } from "next";
import HistorySession from "../../components/HistorySession";

export const metadata: Metadata = {
  title: "Historique CDG 2026 • DST Airlines",
  description: "Accès aux données historiques des vols de Paris-CDG.",
};

export default function HistoryPage() {
  return <HistorySession />;
}
