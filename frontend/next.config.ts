import type { NextConfig } from "next";

const common: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  devIndicators: false,
  turbopack: { root: import.meta.dirname },
  experimental: { optimizePackageImports: ["lucide-react", "framer-motion", "radix-ui"] },
};

const local: NextConfig = {
  ...common,
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "same-origin" },
        ],
      },
    ];
  },
};

/** Static files for GitHub Pages, built by online-demo/build.mjs. */
const onlineDemo: NextConfig = { ...common, experimental: { ...common.experimental, cpus: 3 }, output: "export", trailingSlash: true, basePath: process.env.NEXT_PUBLIC_BASE_PATH };

export default process.env.NEXT_PUBLIC_ONLINE_DEMO === "1" ? onlineDemo : local;
