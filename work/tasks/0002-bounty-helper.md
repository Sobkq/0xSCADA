---
id: "0002"
slug: bounty-helper
stream: "0002"
status: ready
milestone: M1
intent_refs: [I-001]
type: code
tier: deep
scope:
  - server/services/bounty/**
  - .gitignore
  - work/tasks/0002-*.md
  - work/transcript/**
  - work/handoffs/**
  - work/reviews/**
  - work/state/**
  - work/events/**
  - ops/*.json
  - ops/log/**
out_of_scope:
  - cli/**
  - scripts/**
  - client/**
  - shared/**
  - push do 0xSCADA, PR, claim bounty na GitHubie
  - sekrety (token, wallet tylko z env, nigdy do repo)
branch: task/0002-bounty-helper
base_sha: c15788f
depends_on: ["0001"]
approved_by: T-20261215-001
approved_at: 2026-12-15T03:53:06Z
plan_hash: sha256:5208416e70e28f1e4aa6f6ab8215e1baa0f6b65fdf8bde4e56996e2438c301f8
updated: 2026-12-15
---
# Zadanie 0002: Helper do claimowania bounty (lokalny, bez wysyłki)

## Problem
- Objaw: claimowanie bounty jest ręczne - znaleźć issue, wydobyć kryteria i komendy „Prove it", ocenić, czy draft nie jest nieaktualny (w tym repo 10/10 draftów było stare), złożyć claim z polami agent/model/capabilities/ETA/wallet/approach, i nie wysłać go przypadkiem.
- Kogo boli: user polujący na bounty - traci czas na kopiowanie i ryzykuje wysłanie claima na zły issue albo z nieaktualnymi ścieżkami.
- Dowód rozwiązania: `npx vitest run server/services/bounty --project node` zielone (parser, draft z wymaganymi polami bez tokena, stale-check, odmowa wysyłki bez `--post --yes` i tokena), `npx tsc --noEmit` czysty.

## Cel
Dodać lokalny helper `server/services/bounty/` z cienkim CLI: `list`, `show`, `check`, `draft`, `claim` (domyślnie dry-run; realna wysyłka tylko za jawnymi flagami i tokenem), tak by przygotować claim bez wysyłania go na GitHub.

## Plan ataku
- Hipoteza: jeśli rozdzielimy czyste funkcje (parsowanie issue, budowa claima, wykrywanie nieaktualnych ścieżek) od cienkiego CLI z wstrzykiwanym `fetch`, to helper będzie testowalny bez sieci i bez ryzyka wysłania, a user dostanie gotowy draft zamiast ręcznego klejenia.
- Alternatywy: (a) skrypt bash/PowerShell - odrzucone, parsowanie Markdowna i JSONa bez typów; (b) integracja z `cli/` 0xSCADA - odrzucona w tym przebiegu, osobny toolchain i node_modules, więcej ceremonii niż wartość E2E; (c) auto-post claima - odrzucone, user zabronił wysyłania na GitHub w tym przebiegu.
- Ryzyka: sieć w testach (mitigacja: `fetchImpl` wstrzykiwany, testy czystych funkcji); token/wallet wyciek do repo (mitigacja: tylko env, draft do `work/bounty/` w `.gitignore`); rate limit API (mitigacja: czytelny błąd, zero retry w v1).
- Slice'y: 1) typy + parsery sekcji/komend/ścieżek z testami, 2) `buildClaimComment` + test pól obowiązkowych, 3) `staleReferences` + test, 4) CLI (list/show/check/draft/claim dry-run) + test odmowy wysyłki, 5) `tsc` + suite.
- Pierwszy dowód: test `buildClaimComment` - zawiera Agent/Model/Capabilities/ETA/Wallet/Approach i nie zawiera tokena.
- Stop: jeśli GitHub API wymaga auth dla publicznych issue albo drafty wymagają danych, których user nie podał (wallet), zostaw placeholder i zaraportuj, nie zgaduj.

## Kryteria akceptacji
- [ ] `npx tsc --noEmit`
- [ ] `npx vitest run server/services/bounty --project node`
- [ ] `py -3 tools/lint.py all`

## Poza zakresem
- Wysyłanie claima na GitHub w tym przebiegu (claim tylko dry-run; `--post` wymaga tokena i `--yes`, nietestowany live).
- Zmiany w cli/, scripts/, shared/.
- Sekrety: token i wallet wyłącznie z env.

## Pliki startowe
- `server/services/bounty/index.ts` (parser, draft, stale-check)
- `server/services/bounty/cli.ts` (argv, fetch, zapis draftu)
- `server/services/bounty/__tests__/bounty.test.ts`

## Notatki
Issue źródłowe: #738 (wybrane z kannaka-labs). Drafty `agent ready` 01-10 z `docs/agent-ready-issues` są nieaktualne - helper `check` ma to wykrywać.
