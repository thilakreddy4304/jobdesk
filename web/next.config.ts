import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // The sidebar's Sign out link sits bottom-left, so keep the dev-only Next.js badge out of its way.
  devIndicators: { position: "bottom-right" },
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
