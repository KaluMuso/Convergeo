export const STUB_PORT = 54999;
export const STUB_ORIGIN = `http://127.0.0.1:${STUB_PORT}`;
export const ORIGINS = {
  customer: "http://localhost:3100",
  vendor: "http://localhost:3101",
  admin: "http://localhost:3102",
} as const;
