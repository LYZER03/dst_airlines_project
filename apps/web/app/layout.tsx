import type { Metadata, Viewport } from "next";
import "./globals.css";
export const metadata: Metadata = {
  title: "DST Airlines · Suivi des vols",
  description:
    "Carte des vols simulés en Europe et historique de Paris-CDG en 2026.",
  icons: { icon: "/brand.svg" },
};
export const viewport: Viewport = {
  themeColor: "#0c121e",
  viewportFit: "cover",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fr">
      <body>{children}</body>
    </html>
  );
}
