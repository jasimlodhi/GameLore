import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    // In development, requests to /api are forwarded to FastAPI on port 8000.
    // The browser only ever talks to localhost:5173, so no CORS issues locally.
    proxy: {
      "/api": "http://localhost:8000",
    },
  },
});
