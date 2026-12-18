---
id: "0004"
slug: nats-options-752
stream: "0004"
status: ready
milestone: M1
intent_refs: [I-001]
type: code
tier: deep
scope:
  - server/services/nats/**
  - server/__tests__/nats-options.test.ts
  - docker/edge/Dockerfile
  - .env.example
  - work/tasks/0004-*.md
  - work/transcript/**
  - work/handoffs/**
  - work/reviews/**
  - work/state/**
  - work/events/**
  - work/bounty/**
  - ops/*.json
  - ops/log/**
out_of_scope:
  - inne Dockerfile'e i docker-compose.yml (issue jawnie ich nie zmienia)
  - server/ poza services/nats i nowym testem
  - push do 0xSCADA, PR, claim bounty
  - sekrety (NATS_PASSWORD nigdy do repo/logu)
branch: task/0004-nats-options-752
base_sha: c2710fe
depends_on: ["0003"]
approved_by: T-20261215-001
approved_at: 2026-12-16T00:03:04Z
plan_hash: sha256:4f5737b32bddf65471a8bb53e82a3cf93f24b9b8dda9c61ea28236c2fe242092
updated: 2026-12-16
---
# Zadanie 0004: NATS connect options z env i edge healthcheck (kannaka-labs #752)

## Problem
- Objaw: `NatsPublisher.connect()` podaje tylko URL, więc edge łączy się anonimowo, a swarm odmawia anonimowych publikacji na `scada.events`; `docker/edge/Dockerfile` probe'uje `http://localhost:5000/api/health`, co w Alpine (::1) daje zawsze unhealthy, bo serwer słucha IPv4.
- Kogo boli: operator edge - nie może publikować do swarmu i widzi fałszywy unhealthy kontenera.
- Dowód rozwiązania: `natsConnectOptions` dodaje `user`/`pass` tylko z `NATS_USER`+`NATS_PASSWORD`, nie z URL; log URL bez userinfo + nazwa usera; Dockerfile probe 127.0.0.1; nowy test 4+ zielony; istniejące testy NATS zielone.

## Cel
Zaimplementować #752 lokalnie: opcje połączenia NATS z env, bezpieczne logowanie i poprawny edge healthcheck - bez pusha, PR i claimu.

## Plan ataku
- Hipoteza: jeśli opcje połączenia powstaną w czystej funkcji `natsConnectOptions(env)` testowalnej bez sieci, a `connect()` użyje ich i zaloguje zsanityzowany URL, to edge połączy się z poświadczeniami bez wkładania ich do URL; zmiana `localhost`→`127.0.0.1` usuwa fałszywy unhealthy, a testy obu zachowań są deterministyczne.
- Alternatywy: (a) wkleić user/pass w URL - odrzucone, wyciek w logach i historii; (b) parsować poświadczenia z URL - odrzucone, issue tego zakazuje; (c) zmieniać też inne Dockerfile'e - odrzucone, issue jawnie zostawia je na później.
- Ryzyka: regresja opt-in z 0001 (mitigacja: `nats-opt-in.test.ts` w kryteriach); log wyciekający hasło (mitigacja: test sanitize); brak NATS_USER w środowisku (credentials tylko gdy oba ustawione).
- Slice'y: 1) `options.ts` + sanitize, 2) testy (4+), 3) `connect()` używa opcji i loguje usera, 4) Dockerfile, 5) tsc + suite + lint.
- Pierwszy dowód: test `natsConnectOptions` z `NATS_USER`+`NATS_PASSWORD` zawiera user/pass, a URL z userinfo jest czyszczony do logu.
- Stop: jeśli zmiana `connect()` łamie `nats-opt-in.test.ts` (mock nats), popraw mock w scope testów NATS albo wróć do usera.

## Kryteria akceptacji
- [ ] `npx tsc --noEmit`
- [ ] `npx vitest run server/__tests__/nats-options.test.ts --project node`
- [ ] `npx vitest run server/services/nats --project node`
- [ ] `py -3 tools/lint.py all`

## Poza zakresem
- Inne Dockerfile'e i docker-compose (edge tylko).
- Realne połączenie ze swarmem, claim, PR.

## Pliki startowe
- `server/services/nats/index.ts`
- `server/services/nats/options.ts` (nowy)
- `server/__tests__/nats-options.test.ts` (nowy)
- `docker/edge/Dockerfile`

## Notatki
Issue #752 jest otwarty, a opis brzmi jak ukończona praca; weryfikacja main pokazała brak `options.ts`, brak `NATS_USER` i stary probe - to realna praca. Claim: tylko draft lokalny, zero wysyłki.
