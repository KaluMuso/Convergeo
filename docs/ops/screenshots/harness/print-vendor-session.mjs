// Mint a harness session cookie for Playwright (stdout: cookie value only).
import { startMockBackend } from "./mock-backend.mjs";

const port = Number(process.env.MOCK_PORT ?? "54339");
const mock = await startMockBackend({ port });
mock.setRoles(["vendor"]);
const { value } = mock.sessionCookie();
process.stdout.write(value);
await mock.close();