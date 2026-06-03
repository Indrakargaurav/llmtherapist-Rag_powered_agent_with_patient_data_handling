/** @type {import('next').NextConfig} */
const nextConfig = {
  // Static export only for production build (Docker). Dev server runs without it to avoid hangs.
  ...(process.env.NODE_ENV === 'production' && { output: 'export' }),
  trailingSlash: true,
};

module.exports = nextConfig;
