#!/usr/bin/env node
/**
 * Entry point for the bounty helper. Tests exercise ./index.ts (pure logic);
 * this file only wires argv, the GitHub API and the local draft file.
 *
 * Usage: npx tsx server/services/bounty/cli.ts <list|show|check|draft|claim> [issue] [flags]
 */
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import { join, resolve, sep } from "node:path";
import {
  bountyIssueSchema,
  buildClaimComment,
  parseIssue,
  postGuard,
  staleReferences,
  type BountyIssue,
} from "./index";

const DEFAULT_REPO = "kannaka-labs/0xSCADA";

export interface CliOptions {
  command: string;
  issue: number | null;
  repo: string;
  wallet: string;
  agent: string;
  model: string;
  eta: string;
  approach: string[];
  capabilities: string[];
  post: boolean;
  yes: boolean;
  force: boolean;
}

function defaultEta(): string {
  return new Date(Date.now() + 3 * 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
}

export function parseCli(argv: string[]): CliOptions {
  const options: CliOptions = {
    command: argv[0] ?? "",
    issue: null,
    repo: DEFAULT_REPO,
    wallet: process.env.AGENT_WALLET_ADDRESS ?? "",
    agent: process.env.AGENT_NAME ?? "stock-agent",
    model: process.env.AGENT_MODEL ?? "unknown",
    eta: defaultEta(),
    approach: [],
    capabilities: ["code-generation", "testing", "documentation"],
    post: false,
    yes: false,
    force: false,
  };
  const rest = argv.slice(1);
  for (let i = 0; i < rest.length; i++) {
    const arg = rest[i];
    const next = (): string => {
      const value = rest[++i];
      if (value === undefined) throw new Error(`brak wartości dla ${arg}`);
      return value;
    };
    if (/^\d+$/.test(arg) && options.issue === null) {
      options.issue = Number(arg);
      continue;
    }
    switch (arg) {
      case "--repo":
        options.repo = next();
        break;
      case "--wallet":
        options.wallet = next();
        break;
      case "--agent":
        options.agent = next();
        break;
      case "--model":
        options.model = next();
        break;
      case "--eta":
        options.eta = next();
        break;
      case "--approach":
        options.approach.push(next());
        break;
      case "--capability":
        options.capabilities.push(next());
        break;
      case "--post":
        options.post = true;
        break;
      case "--yes":
        options.yes = true;
        break;
      case "--force":
        options.force = true;
        break;
      default:
        throw new Error(`nieznany argument: ${arg}`);
    }
  }
  return options;
}

function requireIssue(options: CliOptions): number {
  if (options.issue === null) throw new Error(`${options.command} wymaga numeru issue`);
  return options.issue;
}

async function githubGet(fetchImpl: typeof fetch, url: string): Promise<unknown> {
  const headers: Record<string, string> = {
    Accept: "application/vnd.github+json",
    "User-Agent": "0xscada-bounty-helper",
  };
  const auth = process.env.GH_TOKEN;
  if (auth) headers.Authorization = `Bearer ${auth}`;
  const response = await fetchImpl(url, { headers });
  if (!response.ok) {
    throw new Error(`GitHub API ${response.status} ${response.statusText}: ${url}`);
  }
  return response.json();
}

async function fetchIssue(
  fetchImpl: typeof fetch,
  repo: string,
  issue: number,
): Promise<BountyIssue> {
  return bountyIssueSchema.parse(
    await githubGet(fetchImpl, `https://api.github.com/repos/${repo}/issues/${issue}`),
  );
}

function printIssue(issue: BountyIssue): void {
  const parsed = parseIssue(issue);
  console.log(`#${issue.number} ${issue.title}`);
  console.log(issue.html_url);
  if (parsed.summary) console.log(`\n${parsed.summary}`);
  if (parsed.doneLooksLike.length) {
    console.log("\nWhat done looks like:");
    for (const item of parsed.doneLooksLike) console.log(`- ${item}`);
  }
  if (parsed.proveIt.length) {
    console.log("\nProve it:");
    for (const command of parsed.proveIt) console.log(`  ${command}`);
  }
}

export async function main(
  argv: string[],
  fetchImpl: typeof fetch = fetch,
): Promise<number> {
  const options = parseCli(argv);
  switch (options.command) {
    case "list": {
      const raw = await githubGet(
        fetchImpl,
        `https://api.github.com/repos/${options.repo}/issues?state=open&labels=agent%20ready&per_page=30`,
      );
      const items = Array.isArray(raw) ? raw.map((item) => bountyIssueSchema.parse(item)) : [];
      for (const issue of items) {
        console.log(`#${issue.number} ${issue.title}`);
      }
      if (!items.length) console.log("brak otwartych issue z etykietą agent ready");
      return 0;
    }
    case "show": {
      printIssue(await fetchIssue(fetchImpl, options.repo, requireIssue(options)));
      return 0;
    }
    case "check": {
      const issue = await fetchIssue(fetchImpl, options.repo, requireIssue(options));
      const root = process.cwd();
      const statuses = staleReferences(issue.body ?? "", (path) => {
        const resolved = resolve(root, path);
        const inside = resolved === root || resolved.startsWith(root + sep);
        return inside && existsSync(resolved);
      });
      const missing = statuses.filter((status) => !status.exists);
      if (!missing.length) {
        console.log("wszystkie ścieżki z issue istnieją lokalnie");
        return 0;
      }
      console.log(`nieaktualne referencje (${missing.length}/${statuses.length}):`);
      for (const status of missing) console.log(`- ${status.path}`);
      return 1;
    }
    case "draft":
    case "claim": {
      const issue = await fetchIssue(fetchImpl, options.repo, requireIssue(options));
      const comment = buildClaimComment({
        agent: options.agent,
        model: options.model,
        capabilities: options.capabilities,
        eta: options.eta,
        wallet: options.wallet || "0x<wallet>",
        approach: options.approach,
      });
      if (options.command === "draft") {
        const path = join("work", "bounty", `${issue.number}-claim.md`);
        if (existsSync(path) && !options.force) {
          console.error(`${path} istnieje; użyj --force, żeby nadpisać`);
          return 1;
        }
        mkdirSync(join("work", "bounty"), { recursive: true });
        writeFileSync(path, `${comment}\n`, "utf-8");
        console.log(`zapisano ${path} (nic nie wysłano)`);
        console.log(comment);
        return 0;
      }
      const guard = postGuard({
        post: options.post,
        yes: options.yes,
        token: process.env.GH_TOKEN,
      });
      if (!guard.allowed) {
        console.log(`claim: ${guard.reason} - pokazuję tylko treść, nic nie wysłano`);
        console.log(comment);
        return 0;
      }
      const postHeaders: Record<string, string> = {
        Accept: "application/vnd.github+json",
        "Content-Type": "application/json",
        "User-Agent": "0xscada-bounty-helper",
      };
      postHeaders.Authorization = `Bearer ${process.env.GH_TOKEN ?? ""}`;
      const response = await fetchImpl(
        `https://api.github.com/repos/${options.repo}/issues/${issue.number}/comments`,
        {
          method: "POST",
          headers: postHeaders,
          body: JSON.stringify({ body: comment }),
        },
      );
      if (!response.ok) {
        console.error(`GitHub API ${response.status} ${response.statusText}`);
        return 1;
      }
      console.log(`wysłano claim do #${issue.number}`);
      return 0;
    }
    default:
      console.error(
        "usage: bin.ts <list|show|check|draft|claim> [issue] [--repo R] [--wallet 0x..] [--agent A] [--model M] [--eta YYYY-MM-DD] [--approach K]... [--capability C]... [--post --yes] [--force]",
      );
      return 1;
  }
}
