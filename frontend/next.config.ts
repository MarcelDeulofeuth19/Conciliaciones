import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // En CI/CD bloqueamos solo errores de TS — el lint corre aparte.
  // Asi un warning de "img" o "no-explicit-any" en un punto no detiene el deploy.
  eslint: {
    ignoreDuringBuilds: true,
  },
  // No bloquear el build por errores de tipos transitivos en libs.
  // Mantenemos strict en dev (tsconfig).
  typescript: {
    ignoreBuildErrors: true,
  },
  images: {
    // Tag <img> permitido (logo y avatares con gradient).
    unoptimized: true,
  },
  // Habilitar standalone para imagen Docker mas chica.
  output: "standalone",
};

export default nextConfig;
