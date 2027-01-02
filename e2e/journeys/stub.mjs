/**
 * Stand-in for Supabase Auth and the Vergeo API, for the browser journeys that
 * run without staging. Test data only; it talks to nothing outside this machine.
 * It holds just enough state for the screens to move, and records every request
 * so a test can check what the app actually sent.
 */
import { createSign, generateKeyPairSync, randomUUID } from "node:crypto";
import { createServer } from "node:http";

const PORT = Number(process.env.JOURNEY_STUB_PORT ?? 54999);
const ORIGIN = `http://127.0.0.1:${PORT}`;
const ISSUER = `${ORIGIN}/auth/v1`;
const KID = "journey-key";
const { privateKey, publicKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });

const b64 = (value) => Buffer.from(JSON.stringify(value)).toString("base64url");

function userFor(role) {
  const id = {
    customer: "a1000000-0000-4000-8000-000000000001",
    vendor: "a1000000-0000-4000-8000-000000000004",
    admin: "a1000000-0000-4000-8000-000000000009",
  }[role];
  return {
    id,
    aud: "authenticated",
    role: "authenticated",
    email: `${role}@journeys.example.test`,
    phone: "",
    app_metadata: { roles: [role] },
    user_metadata: {},
    created_at: "2026-01-01T00:00:00Z",
  };
}

function session(role) {
  const user = userFor(role);
  const now = Math.floor(Date.now() / 1000);
  const body = `${b64({ alg: "RS256", typ: "JWT", kid: KID })}.${b64({
    iss: ISSUER,
    sub: user.id,
    aud: "authenticated",
    role: "authenticated",
    iat: now,
    exp: now + 3600,
    app_metadata: user.app_metadata,
  })}`;
  const signature = createSign("RSA-SHA256").update(body).sign(privateKey, "base64url");
  return {
    access_token: `${body}.${signature}`,
    refresh_token: randomUUID(),
    token_type: "bearer",
    expires_in: 3600,
    expires_at: now + 3600,
    user,
  };
}

function roleOf(request) {
  const token = (request.headers.authorization ?? "").replace(/^Bearer /, "");
  try {
    return JSON.parse(Buffer.from(token.split(".")[1], "base64url")).app_metadata.roles[0];
  } catch {
    return null;
  }
}

let routes = [];
let requests = [];
/** Optional scenario snapshot for journey assertions (stock, payment attempts, …). */
let readJourneyState = () => ({});

/** Each journey file registers its own routes; see the files in ./data. */
const scenarios = {
  vendor: () => import("./data/vendor.mjs"),
  admin: () => import("./data/admin.mjs"),
  customer: () => import("./data/customer.mjs"),
  customer_two_shop: () => import("./data/customer-two-shop.mjs"),
  customer_momo_retry: () => import("./data/customer-momo-retry.mjs"),
  vendor_first_listing: () => import("./data/vendor-first-listing.mjs"),
};

const server = createServer(async (request, response) => {
  const url = new URL(request.url, ORIGIN);
  const send = (status, body) => {
    response.writeHead(status, {
      "Content-Type": "application/json",
      "Access-Control-Allow-Origin": request.headers.origin ?? "*",
      "Access-Control-Allow-Credentials": "true",
      "Access-Control-Allow-Headers": request.headers["access-control-request-headers"] ?? "*",
      "Access-Control-Allow-Methods": "GET,POST,PUT,PATCH,DELETE,OPTIONS",
    });
    response.end(body === undefined ? "" : JSON.stringify(body));
  };
  if (request.method === "OPTIONS") return send(204);

  let raw = "";
  for await (const chunk of request) raw += chunk;
  let body = null;
  try {
    body = raw ? JSON.parse(raw) : null;
  } catch {
    body = raw;
  }

  if (url.pathname === "/__test/ready") return send(200, { ok: true });
  if (url.pathname === "/__test/reset") {
    const scenarioKey = body?.scenario;
    const loader = scenarios[scenarioKey];
    if (!loader) {
      return send(400, { error: { code: "unknown_scenario", message: scenarioKey } });
    }
    const module = await loader();
    const created = module.createRoutes();
    if (Array.isArray(created)) {
      routes = created;
      readJourneyState = () => ({});
    } else {
      routes = created.routes;
      readJourneyState =
        typeof created.state === "function" ? created.state : () => created.state ?? {};
    }
    requests = [];
    const authRole =
      body?.role ??
      (scenarioKey.startsWith("customer")
        ? "customer"
        : scenarioKey.startsWith("vendor")
          ? "vendor"
          : scenarioKey);
    return send(200, session(authRole));
  }
  if (url.pathname === "/__test/requests") return send(200, requests);
  if (url.pathname === "/__test/state") return send(200, readJourneyState());

  if (url.pathname === "/auth/v1/.well-known/jwks.json") {
    return send(200, {
      keys: [{ ...publicKey.export({ format: "jwk" }), kid: KID, alg: "RS256", use: "sig" }],
    });
  }
  if (url.pathname === "/auth/v1/user") {
    const role = roleOf(request);
    return role ? send(200, userFor(role)) : send(401, { message: "no session" });
  }

  const match = routes.find(
    ([method, pattern]) => method === request.method && pattern.test(url.pathname),
  );
  requests.push({
    method: request.method,
    path: url.pathname,
    search: url.search,
    body,
    role: roleOf(request),
    answered: Boolean(match),
  });
  if (!match) return send(404, { error: { code: "not_stubbed", message: url.pathname } });
  const [status, payload] = match[2]({ url, body, role: roleOf(request) });
  return send(status, payload);
});

server.listen(PORT, "127.0.0.1");
