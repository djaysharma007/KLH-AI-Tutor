import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/auth": "http://localhost:8000",
      "/courses": "http://localhost:8000",
      "/lessons": "http://localhost:8000",
      "/jobs": "http://localhost:8000",
      "/progress": "http://localhost:8000",
      "/admin": "http://localhost:8000",
      "/media": "http://localhost:8000",
      "/health": "http://localhost:8000"
    }
  }
});
