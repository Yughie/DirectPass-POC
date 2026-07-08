export const apiOrigin = import.meta.env.VITE_API_ORIGIN || "http://127.0.0.1:8000";
export const streamOrigin = apiOrigin.replace(/^http/, "ws");
