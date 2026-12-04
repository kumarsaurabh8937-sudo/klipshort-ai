/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Allow verification builds without replacing a running dev server's files.
  distDir: process.env.NEXT_BUILD_DIR || '.next',
  images: {
    remotePatterns: [
      {
        protocol: 'https',
        hostname: '**.r2.cloudflarestorage.com',
      },
      {
        protocol: 'https',
        hostname: '**.r2.dev',
      },
    ],
  },
};

module.exports = nextConfig;
