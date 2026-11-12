import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "export",
  ...(process.env.NODE_ENV === "development" ? {
    async rewrites() {return [{source: "/api/v1/:path*", destination: `${process.env.CLOUDMATCH_API_URL || "http://127.0.0.1:8000"}/api/v1/:path*`}];},
  } : {}),
};

export default nextConfig;
