import { describe, expect, it, vi } from "vitest";
import { main } from "../cli";

const issuePayload = {
  number: 738,
  title: "Przykład",
  body: "## Prove it\n```bash\nnpm test\n```",
  html_url: "https://github.com/kannaka-labs/0xSCADA/issues/738",
  state: "open",
  labels: [],
};

describe("claim wiring", () => {
  it("without flags only fetches the issue and never POSTs", async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fetchImpl: typeof fetch = async (input, init) => {
      calls.push({ url: String(input), init });
      return new Response(JSON.stringify(issuePayload), { status: 200 });
    };
    const log = vi.spyOn(console, "log").mockImplementation(() => {});

    const code = await main(["claim", "738"], fetchImpl);

    log.mockRestore();
    expect(code).toBe(0);
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toContain("/issues/738");
    expect(calls[0].init?.method).toBeUndefined();
  });
});
