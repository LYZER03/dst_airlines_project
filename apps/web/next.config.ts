import { createMDX } from "fumadocs-mdx/next";
import type { NextConfig } from "next";
const config: NextConfig = {
  output: "export",
  images: { unoptimized: true },
  devIndicators: false,
};
export default createMDX({ macro: { include: ["docs.ts"] } })(config);
