---
id: stream-0001-nats-opt-in
status: final
verdict: pass
reviewed_sha: 5ddc3f4
milestone: M1
intent_refs: [I-001]
updated: 2026-12-15
---
# Review stream-0001

## Werdykt
`pass`. Blocking z rundy 1 rozwiązany: `base_sha: 8253fcc` i `scope-check 0001` → OK (zostaje ostrzeżenie o zadeklarowanym `scope+`). Wzorzec `.env*` domknięty: hook blokuje wszystko `(^|/)\.env` poza dokładnie `.env.example|.env.sample|.env.template`. `tsc`, wskazane suite i `lint all` zielone; zostają świadomie przyjęte ograniczenia.

## Problem-first
- Objaw z zadania (`work/tasks/0001-nats-opt-in-738.md:43`): domyślny fallback na `nats://swarm.ninja-portal.com:4222` i symulator włączony domyślnie wszędzie, bez jasnego logu.
- Dowód, że zniknął: `server/services/nats/index.ts:19,23-26` - bez `NATS_URL` brak `connect`, log „NATS disabled"; brak adresu swarmu w kodzie. `server/simulator.ts:136-143,147-155,176-177` - dev-only default, jawne `true/false` wygrywa, log stanu, `start()` respektuje `enabled`.
- Testy nie są puste: `nats-opt-in.test.ts:27-36` (bez URL zero connect, publish false), `simulator-default.test.ts:35-45` (poza dev zero timerów), `:47-81` (dev default i precedencja env). Na starym kodzie pierwszy test NATS i pierwszy test symulatora byłyby czerwone.
- Czy zmiana tylko dodaje funkcję? Nie: odwraca niebezpieczne domyślne zachowania i usuwa hardcoded adres busa.

## Zgodność z klauzulami
| Klauzula | Ocena | Dowód |
|---|---|---|
| I-001 | zgodna | Realny issue #738 w sandboxie: `npx tsc --noEmit` → exit 0; 24 testy w 3 plikach passed; `py -3 tools/lint.py all` → OK; `scope-check 0001` → OK; handoff zapisany. |

## Kryteria ukończenia
- [x] `npx tsc --noEmit` → exit 0
- [x] `npx vitest run server/services/nats --project node` → 2 passed
- [x] `npx vitest run server/__tests__/simulator-default.test.ts --project node` → 4 passed
- [x] `npx vitest run server/__tests__/simulator-analog.test.ts --project node` → 18 passed
- [x] `py -3 tools/lint.py all` → OK
- [x] `py -3 tools/lint.py task --ready 0001` → OK
- [x] `py -3 tools/scope-check.py 0001` → OK (ostrzeżenie scope+ dla `tools/hooks/pre-commit`)

## Regresje
Brak w uruchomionym zakresie: `tsc` czysty (strict, bez `any`), oba suite'y symulatora i test NATS zielone, `lint all` i `scope-check` zielone. Pełny `npx vitest run` → 4099/4116 passed; 2 czerwone pliki środowiskowe potwierdzone: `test/integrity/e2e-pipeline.test.ts` (brak `openssl`) i `client/src/lib/__tests__/api-credential.test.ts` (`sessionStorage` undefined w jsdom); żaden nie dotyka zmienianego kodu.

## Scope creep
`scope-check 0001` → OK. Jedyny plik poza scope: `tools/hooks/pre-commit`, jawnie `scope+` w handoffie - uzasadniony (fałszywy alarm `.env.example` w `work/state/violations-archive.log`). Reszta diffu w scope.

## Uczciwość handoffu
Sprawdzone: `tsc` 0 błędów, suite'y 2/4/18, `lint all` OK, pełny suite z przyczyną obu czerwonych plików. „Założone" ogranicza się do świadomego kosztu deploymentów bez `NATS_URL`. `sha: 5ddc3f4` wskazuje commit kodu (handoff `c99a7f5`). Handoff opisuje `base_sha` i wyjątek hooka w Decyzjach.

## Uwagi (kolejność ważności)
1. `tools/hooks/pre-commit:72-73` - drobne, rozwiązane: logika `ENV_STAGED` przetestowana wykonaniem; ochrona prawdziwych sekretów nieosłabiona.
2. `work/handoffs/0001-nats-opt-in-738.md:28` - drobne, świadomie przyjęte: 2 czerwone pliki środowiskowe niezwiązane ze zmianą.
3. `work/handoffs/0001-nats-opt-in-738.md:31` - drobne, świadomie przyjęte: deploymenty bez `NATS_URL` muszą go ustawić (koszt z issue).
4. `work/tasks/0001-nats-opt-in-738.md:33` - drobne: `base_sha` poprawiony po review; pole poza `plan_hash`, approve ważne.
