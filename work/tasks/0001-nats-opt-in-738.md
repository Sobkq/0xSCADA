---
id: "0001"
slug: nats-opt-in-738
stream: "0001"
status: ready
milestone: M1
intent_refs: [I-001]
type: code
tier: deep
scope:
  - server/services/nats/index.ts
  - server/services/nats/__tests__/**
  - server/simulator.ts
  - server/__tests__/simulator-default.test.ts
  - server/__tests__/simulator-analog.test.ts
  - .env.example
  - work/tasks/0001-*.md
  - work/transcript/**
  - work/handoffs/**
  - work/reviews/**
  - work/state/**
  - work/events/**
  - ops/*.json
  - ops/log/**
out_of_scope:
  - shared/**
  - client/**
  - contracts/**
  - inne serwery i usługi
  - push do 0xSCADA, PR, claim bounty
  - zmiana polityki modeli
branch: task/0001-nats-opt-in
base_sha: c177258
depends_on: []
approved_by: T-20261215-001
approved_at: 2026-12-15T03:26:03Z
plan_hash: sha256:c270e750d1ab9c623e135ba136187075736d6d43ea0ff9be9540dbc9922fd2b1
updated: 2026-12-15
---
# Zadanie 0001: NATS opt-in i symulator domyślnie tylko w dev (kannaka-labs #738)

## Problem
- Objaw: lokalny serwer dev domyślnie łączy się ze współdzielonym swarmem (`server/services/nats/index.ts:17` fallback na `nats://swarm.ninja-portal.com:4222`) i publikuje symulowane eventy SCADA co 10 s (`server/simulator.ts:135` domyślnie enabled), bez jasnego logu, że są symulowane. Issue kannaka-labs/0xSCADA#738.
- Kogo boli: zespół 0xSCADA - fałszywe eventy roślinne lądują we wspólnym busie i nie da się ich cofnąć (brak JetStream dla `scada.events`); user lokalnie nie wie, do czego się podłączył.
- Dowód rozwiązania: bez `NATS_URL` test nie wywołuje `nats.connect`; symulator poza development nie startuje; log startupu mówi URL/„disabled” i stan symulatora; wskazane suite zielone.

## Cel
Zrobić NATS opt-in (bez domyślnego URL), domyślnie wyłączyć symulator poza `NODE_ENV=development` (jawne `SIMULATOR_ENABLED` wygrywa), zalogować stan na starcie i pokryć to deterministycznymi testami bez sieci.

## Plan ataku
- Hipoteza: usunięcie domyślnego adresu swarmu plus dev-only default symulatora eliminuje przypadek „local dev publikuje symulowane eventy do współdzielonego busa”, a jawny log sprawia, że operator wie, do czego jest podłączony; testy na mocku `nats` i fake timerach udowodnią to bez sieci.
- Alternatywy: (a) zostawić URL, tylko wyłączyć symulator - odrzucone, inne procesy mogą publikować; (b) publikować symulowane na osobnym subject - odrzucone, nie usuwa przypadku, konsumenci mogą subskrybować oba; (c) tylko logować - odrzucone, nie zmienia zachowania.
- Ryzyka: zmiana domyślnego symulatora psuje istniejące testy (mitigacja: uruchomić oba suite'y symulatora); NATS bez URL psuje deploymenty polegające na domyślnym adresie (mitigacja: jawny log + `.env.example`; świadomy koszt z issue); trudny mock (mitigacja: `vi.hoisted` + `vi.mock('nats')`).
- Slice'y: 1) NATS opt-in + test, 2) simulator default + test, 3) logi + `.env.example`, 4) `tsc` + suite'y.
- Pierwszy dowód: `npx vitest run server/services/nats --project node` z testem „bez NATS_URL nie ma connect”.
- Stop: jeśli zmiana domyślnego symulatora wywali więcej niż 2 istniejące suite, ogranicz do NATS opt-in + logu i zaraportuj.

## Kryteria akceptacji
- [ ] `npx tsc --noEmit`
- [ ] `npx vitest run server/services/nats --project node`
- [ ] `npx vitest run server/__tests__/simulator-default.test.ts --project node`
- [ ] `npx vitest run server/__tests__/simulator-analog.test.ts --project node`
- [ ] `py -3 tools/lint.py all`

## Poza zakresem
- Zmiana shared schemas, klienta, kontraktów.
- Push, PR, claim bounty.

## Pliki startowe
- `server/services/nats/index.ts`
- `server/simulator.ts`
- `.env.example`

## Notatki
Wywołanie connect: `server/index.ts:399`. `npm test` to watch mode; używać `npx vitest run`.
Issue wybrany z `docs/agent-ready-issues` nie nadawał się: drafty 01-10 są nieaktualne (kod już je ma). #738 jest realnym, otwartym issue kannaka-labs.
