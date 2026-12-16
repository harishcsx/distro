import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "node:path";

// Each backend is reached through a path prefix, mirroring infra/nginx.conf.
const targets: Record<string, string> = {
  aggregator: process.env.RADIOFED_AGGREGATOR ?? "http://127.0.0.1:8000",
  "hospital-a": process.env.RADIOFED_HOSPITAL_A ?? "http://127.0.0.1:8001",
  "hospital-b": process.env.RADIOFED_HOSPITAL_B ?? "http://127.0.0.1:8002",
  "hospital-c": process.env.RADIOFED_HOSPITAL_C ?? "http://127.0.0.1:8003",
  "research-institute": process.env.RADIOFED_RESEARCH ?? "http://127.0.0.1:8004",
};

const proxy = Object.fromEntries(
  Object.entries(targets).map(([node, target]) => [
    `/svc/${node}`,
    { target, changeOrigin: true, ws: true, rewrite: (p: string) => p.replace(`/svc/${node}`, "") },
  ]),
);

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  server: { port: 5173, proxy },
  preview: { port: 5173, proxy },
  build: { sourcemap: false, chunkSizeWarningLimit: 1200 },
});
