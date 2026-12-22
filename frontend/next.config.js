/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Pages use plain <img>; keeping the image optimizer off removes a public endpoint nobody needs
  images: { unoptimized: true },
  async rewrites() {
    const api = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
    return [{ source: "/api/:path*", destination: `${api}/api/:path*` }];
  },
};
export default nextConfig;
