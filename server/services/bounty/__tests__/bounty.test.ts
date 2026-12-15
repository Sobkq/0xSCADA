import { describe, expect, it } from "vitest";
import {
  bountyIssueSchema,
  buildClaimComment,
  extractCommands,
  extractRepoPaths,
  parseIssue,
  postGuard,
  splitSections,
  staleReferences,
} from "../index";

const body = [
  "## Summary",
  "Krótki opis problemu.",
  "",
  "## Context",
  "- `server/services/nats/index.ts`",
  "- `server/nie-istnieje.ts`",
  "",
  "## What done looks like",
  "- [ ] Zrobić A",
  "- [x] Zrobić B",
  "",
  "## Prove it",
  "```bash",
  "npx tsc --noEmit",
  "# komentarz nie jest komendą",
  "",
  "npx vitest run server/services/nats --project node",
  "```",
].join("\n");

const issue = bountyIssueSchema.parse({
  number: 738,
  title: "Przykładowe issue",
  body,
  html_url: "https://github.com/kannaka-labs/0xSCADA/issues/738",
  state: "open",
  labels: [{ name: "agent ready" }],
});

describe("splitSections", () => {
  it("groups blocks by lowercase heading", () => {
    const sections = splitSections(body);
    expect([...sections.keys()]).toEqual([
      "summary",
      "context",
      "what done looks like",
      "prove it",
    ]);
    expect(sections.get("summary")).toBe("Krótki opis problemu.");
  });
});

describe("parseIssue", () => {
  it("extracts checked and unchecked acceptance items", () => {
    expect(parseIssue(issue).doneLooksLike).toEqual(["Zrobić A", "Zrobić B"]);
  });

  it("extracts only real commands from the fenced prove-it block", () => {
    expect(parseIssue(issue).proveIt).toEqual([
      "npx tsc --noEmit",
      "npx vitest run server/services/nats --project node",
    ]);
  });

  it("returns empty lists for an issue without sections", () => {
    const empty = bountyIssueSchema.parse({ ...issue, body: null });
    expect(parseIssue(empty)).toEqual({ summary: "", context: "", doneLooksLike: [], proveIt: [] });
  });
});

describe("extractCommands", () => {
  it("drops comments and blank lines", () => {
    expect(extractCommands("```bash\n# x\nnpm test\n\n```")).toEqual(["npm test"]);
  });
});

describe("extractRepoPaths", () => {
  it("finds repo paths and ignores prose", () => {
    expect(extractRepoPaths(body)).toEqual([
      "server/nie-istnieje.ts",
      "server/services/nats",
      "server/services/nats/index.ts",
    ]);
  });

  it("knows top-level directories beyond server and non-TS extensions", () => {
    expect(
      extractRepoPaths("`tools/lint.py`, `docker/validator/hardhat.config.ts`, `ops/INTENT.md`"),
    ).toEqual([
      "docker/validator/hardhat.config.ts",
      "ops/INTENT.md",
      "tools/lint.py",
    ]);
  });
});

describe("staleReferences", () => {
  it("marks paths the repository no longer has", () => {
    const statuses = staleReferences(body, (path) => path.includes("nats"));
    expect(statuses).toEqual([
      { path: "server/nie-istnieje.ts", exists: false },
      { path: "server/services/nats", exists: true },
      { path: "server/services/nats/index.ts", exists: true },
    ]);
  });
});

describe("buildClaimComment", () => {
  it("contains every field the claim format requires and no token", () => {
    const comment = buildClaimComment({
      agent: "stock-agent",
      model: "opencode-go/subq-savant-1.4-free",
      capabilities: ["code-generation", "testing"],
      eta: "2026-12-18",
      wallet: "0x1234",
      approach: ["slice 1", "slice 2"],
    });
    expect(comment.startsWith("/agent-claim")).toBe(true);
    expect(comment).toContain("Agent: stock-agent");
    expect(comment).toContain("Model: opencode-go/subq-savant-1.4-free");
    expect(comment).toContain("Capabilities: [code-generation, testing]");
    expect(comment).toContain("Estimated Completion: 2026-12-18");
    expect(comment).toContain("Wallet: 0x1234");
    expect(comment).toContain("- slice 1");
    expect(comment).not.toContain("GH_TOKEN");
    expect(comment).not.toContain("Bearer");
  });

  it("uses an explicit placeholder when the approach is empty", () => {
    const comment = buildClaimComment({
      agent: "a",
      model: "m",
      capabilities: [],
      eta: "2026-12-18",
      wallet: "0x<wallet>",
      approach: [],
    });
    expect(comment).toContain("(uzupełnij podejście z planu ataku)");
  });
});

describe("postGuard", () => {
  it("is dry-run by default", () => {
    expect(postGuard({ post: false, yes: false, token: undefined })).toEqual({
      allowed: false,
      reason: "dry-run: brak --post",
    });
  });

  it("needs --yes", () => {
    expect(postGuard({ post: true, yes: false, token: "t" }).reason).toBe("brak --yes");
  });

  it("needs a token", () => {
    expect(postGuard({ post: true, yes: true, token: undefined }).reason).toBe(
      "brak GH_TOKEN w środowisku",
    );
  });

  it("allows posting only when all three are explicit", () => {
    expect(postGuard({ post: true, yes: true, token: "t" })).toEqual({
      allowed: true,
      reason: "wysyłka dozwolona jawnie",
    });
  });
});

describe("bountyIssueSchema", () => {
  it("rejects an API payload without a title", () => {
    expect(() =>
      bountyIssueSchema.parse({ number: 1, body: null, html_url: "https://x.test", state: "open" }),
    ).toThrow();
  });
});
