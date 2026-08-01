/**
 * Base URL of the TerraViT FastAPI backend.
 *
 * NEXT_PUBLIC_ vars are inlined at build time, so this must be set as a build
 * environment variable on the host (Render/Vercel), not only at runtime.
 * Falls back to the local dev server.
 */
export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") ??
  "http://localhost:8000";
