#!/usr/bin/env node
/**
 * Executable entry point for the bounty helper. Kept separate from cli.ts so
 * tests can import and drive `main()` without executing it.
 */
import { main } from "./cli";

main(process.argv.slice(2))
  .then((code) => {
    process.exitCode = code;
  })
  .catch((error: unknown) => {
    console.error(error instanceof Error ? error.message : String(error));
    process.exitCode = 1;
  });
