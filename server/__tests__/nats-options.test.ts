import { describe, expect, it } from "vitest";
import { natsConnectOptions, sanitizeNatsUrl } from "../services/nats/options";

describe("natsConnectOptions (issue #752)", () => {
  it("returns only the server URL when no credentials are set", () => {
    expect(natsConnectOptions({ NATS_URL: "nats://host:4222" })).toEqual({
      servers: "nats://host:4222",
    });
  });

  it("adds user and password from the environment", () => {
    const options = natsConnectOptions({
      NATS_URL: "nats://host:4222",
      NATS_USER: "edge",
      NATS_PASSWORD: "secret",
    });
    expect(options).toEqual({ servers: "nats://host:4222", user: "edge", pass: "secret" });
  });

  it("ignores partial credentials", () => {
    expect(natsConnectOptions({ NATS_URL: "nats://host:4222", NATS_USER: "edge" })).toEqual({
      servers: "nats://host:4222",
    });
    expect(natsConnectOptions({ NATS_URL: "nats://host:4222", NATS_PASSWORD: "secret" })).toEqual({
      servers: "nats://host:4222",
    });
  });

  it("never copies credentials out of a URL", () => {
    const options = natsConnectOptions({ NATS_URL: "nats://urluser:urlpass@host:4222" });
    expect(options.user).toBeUndefined();
    expect(options.pass).toBeUndefined();
  });
});

describe("sanitizeNatsUrl", () => {
  it("strips userinfo", () => {
    expect(sanitizeNatsUrl("nats://user:pass@host:4222")).toBe("nats://host:4222");
  });

  it("leaves a clean URL unchanged", () => {
    expect(sanitizeNatsUrl("nats://host:4222")).toBe("nats://host:4222");
  });
});
