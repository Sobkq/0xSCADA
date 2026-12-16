/**
 * Connection options for the NATS publisher (issue #752).
 *
 * Credentials come only from NATS_USER / NATS_PASSWORD - never from the URL -
 * and are never written back into it. Log lines go through `sanitizeNatsUrl`,
 * so a URL that already carries userinfo cannot leak a password.
 */
export interface NatsEnv {
  NATS_URL?: string;
  NATS_USER?: string;
  NATS_PASSWORD?: string;
}

export interface NatsConnectOptions {
  servers: string;
  user?: string;
  pass?: string;
}

export function natsConnectOptions(env: NatsEnv = process.env): NatsConnectOptions {
  const options: NatsConnectOptions = { servers: (env.NATS_URL ?? "").trim() };
  const user = (env.NATS_USER ?? "").trim();
  const pass = env.NATS_PASSWORD ?? "";
  // Partial credentials are ignored: an edge with only a user would connect
  // anonymously, which is the failure this issue is about.
  if (user && pass) {
    options.user = user;
    options.pass = pass;
  }
  return options;
}

/** URL without userinfo, safe for logs. Unchanged when it has none. */
export function sanitizeNatsUrl(url: string): string {
  try {
    const parsed = new URL(url);
    if (!parsed.username && !parsed.password) return url;
    Object.assign(parsed, { username: "", password: "" });
    return parsed.toString();
  } catch {
    return url.replace(/\/\/[^@/]*@/, "//");
  }
}
