import Guide from "../Guide";
import { readFileSync } from "node:fs";
import { docs } from "../../../docs";
import { loader } from "fumadocs-core/source";
import { notFound } from "next/navigation";

const source = loader(docs.toFumadocsSource(), { baseUrl: "/documentation" });

export function generateStaticParams() {
  return source.generateParams();
}

const order = ["", "pipeline", "bronze", "silver", "gold", "ml"];
const pages = order.map((slug) => source.getPage(slug ? [slug] : [])!);
type Props = { params: Promise<{ slug?: string[] }> };
export async function generateMetadata({ params }: Props) {
  const page = source.getPage((await params).slug);
  return {
    title: (page?.data.title ?? "Documentation") + " · DST Airlines",
    description: page?.data.description,
  };
}

export default async function Documentation({
  params,
}: {
  params: Promise<{ slug?: string[] }>;
}) {
  const page = source.getPage((await params).slug);
  if (!page) notFound();
  const i = pages.findIndex((item) => item.url === page.url);
  const { body: Content } = await page.data.load();
  const chapters = await Promise.all(
    pages.map(async (p, n) => {
      const text = readFileSync(
        process.cwd() + "/content/docs/" + (order[n] || "index") + ".mdx",
        "utf8",
      );
      const { toc } = await p.data.load();
      const parts = text.split(/^## /m).slice(1);
      return {
        title: p.data.title,
        description: p.data.description || "",
        url: p.url,
        name: order[n] || "start",
        sections: toc
          .filter((h) => h.depth === 2)
          .map((h, j) => ({
            id: h.url.slice(1),
            title: parts[j].split("\n")[0],
            text: parts[j],
          })),
      };
    }),
  );
  return (
    <Guide key={page.url} chapters={chapters} index={i}>
      <Content />
    </Guide>
  );
}
