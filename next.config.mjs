/** @type {import('next').NextConfig} */
const nextConfig = {
  // The game API reads the dataset shards from the filesystem at
  // runtime; make sure they are traced into the serverless function.
  outputFileTracingIncludes: {
    "/api/game": ["./public/data/*.json"],
  },
  async headers() {
    return [
      {
        // Big character dataset shards: let browsers reuse them for a
        // day instead of re-downloading several MB on every game.
        source: "/data/:file(real-[1-8]\\.json|fictional-[1-3]\\.json)",
        headers: [
          {
            key: "Cache-Control",
            value: "public, max-age=86400, stale-while-revalidate=604800",
          },
        ],
      },
    ];
  },
};
export default nextConfig;
