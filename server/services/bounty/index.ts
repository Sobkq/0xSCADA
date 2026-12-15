/**
 * Bounty helper for 0xSCADA-style issues: read-only parsing of an issue body,
 * stale-reference detection and claim drafting.
 *
 * Nothing in this module talks to GitHub. The CLI passes in `fetch` and keeps
 * posting behind explicit flags plus a token from the environment - a helper
 * that can silently submit a claim is a liability, not a tool.
 */
import { z } from "zod";

export const bountyIssueSchema = z.object({
  number: z.number().int().positive(),
  title: z.string(),
  body: z.string().nullable(),
  html_url: z.string().url(),
  state: z.string(),
  labels: z.array(z.object({ name: z.string() })).default([]),
});

export type BountyIssue = z.infer<typeof bountyIssueSchema>;

export interface IssueSections {
  summary: string;
  context: string;
  doneLooksLike: string[];
  proveIt: string[];
}

const SECTION_RE = /^##\s+(.+?)\s*$/;
const CHECKBOX_RE = /^[-*]\s*\[[ xX]\]\s*/;
const FENCE_RE = /```[a-zA-Z]*\r?\n([\s\S]*?)```/g;
const PATH_RE =
  /(?:^|[\s`'"(])((?:server|client|shared|cli|scripts|test|contracts|docs|gateway|kernel|workspace|tools|docker|library|ops|monitoring|migrations|examples|bench|helm|k8s)\/[A-Za-z0-9_./-]+|[A-Za-z0-9_.-]+\.(?:ts|tsx|json|md|sql|ya?ml|sol|toml|py|sh|html|mjs|cjs|css|prisma))/g;

/** Split a Markdown body into `## section` blocks keyed by lowercase heading. */
export function splitSections(body: string): Map<string, string> {
  const sections = new Map<string, string>();
  let current = "";
  let buffer: string[] = [];
  const flush = (): void => {
    if (current) sections.set(current, buffer.join("\n").trim());
    buffer = [];
  };
  for (const line of body.split(/\r?\n/)) {
    const heading = SECTION_RE.exec(line);
    if (heading) {
      flush();
      current = heading[1].toLowerCase();
      continue;
    }
    if (current) buffer.push(line);
  }
  flush();
  return sections;
}

/** Commands from fenced code blocks, without comments and blank lines. */
export function extractCommands(text: string): string[] {
  const commands: string[] = [];
  for (const match of text.matchAll(FENCE_RE)) {
    for (const raw of match[1].split(/\r?\n/)) {
      const line = raw.trim();
      if (line && !line.startsWith("#")) commands.push(line);
    }
  }
  return commands;
}

export function parseIssue(issue: BountyIssue): IssueSections {
  const sections = splitSections(issue.body ?? "");
  const done = sections.get("what done looks like") ?? "";
  const prove = sections.get("prove it") ?? "";
  return {
    summary: sections.get("summary") ?? "",
    context: sections.get("context") ?? "",
    doneLooksLike: done
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter((line) => CHECKBOX_RE.test(line))
      .map((line) => line.replace(CHECKBOX_RE, "")),
    proveIt: extractCommands(prove),
  };
}

/** Repo-looking paths mentioned anywhere in the body (used for staleness). */
export function extractRepoPaths(body: string): string[] {
  const found = new Set<string>();
  for (const match of body.matchAll(PATH_RE)) {
    found.add(match[1].replace(/[.,;:)]+$/, ""));
  }
  return [...found].sort();
}

export interface PathStatus {
  path: string;
  exists: boolean;
}

/** Which paths the issue names no longer exist - the check a stale draft fails. */
export function staleReferences(body: string, exists: (path: string) => boolean): PathStatus[] {
  return extractRepoPaths(body).map((path) => ({ path, exists: exists(path) }));
}

export interface ClaimInput {
  agent: string;
  model: string;
  capabilities: string[];
  eta: string;
  wallet: string;
  approach: string[];
}

/**
 * The `/agent-claim` comment in the shape docs/agent-quickstart.md describes.
 * The wallet comes from the caller (env or flag); no token is ever part of it.
 */
export function buildClaimComment(input: ClaimInput): string {
  const approach = input.approach.length
    ? input.approach
    : ["(uzupełnij podejście z planu ataku)"];
  return [
    "/agent-claim",
    "",
    `Agent: ${input.agent}`,
    `Model: ${input.model}`,
    `Capabilities: [${input.capabilities.join(", ")}]`,
    `Estimated Completion: ${input.eta}`,
    `Wallet: ${input.wallet}`,
    "Approach:",
    ...approach.map((step) => `- ${step}`),
  ].join("\n");
}

export interface PostGuardInput {
  post: boolean;
  yes: boolean;
  token: string | undefined;
}

export interface PostGuard {
  allowed: boolean;
  reason: string;
}

/** Posting is opt-in three times: --post, --yes and a token in the env. */
export function postGuard(input: PostGuardInput): PostGuard {
  if (!input.post) return { allowed: false, reason: "dry-run: brak --post" };
  if (!input.yes) return { allowed: false, reason: "brak --yes" };
  if (!input.token) return { allowed: false, reason: "brak GH_TOKEN w środowisku" };
  return { allowed: true, reason: "wysyłka dozwolona jawnie" };
}
