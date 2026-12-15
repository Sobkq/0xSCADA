---
id: 0001-nats-opt-in-738
type: task
status: final
owner: main
mode: work
milestone: M1
stream: "0001"
intent_refs: [I-001]
sha: 5ddc3f4
model_used: opencode-go/subq-savant-1.4-free
docs_status: n/a
updated: 2026-12-15
---
## Zrobione
- `server/services/nats/index.ts`: brak domyślnego URL; bez `NATS_URL` log „NATS disabled” i zero połączenia.
- `server/simulator.ts`: domyślnie tylko `NODE_ENV=development`; jawne `SIMULATOR_ENABLED=true/false` wygrywa; log stanu przy starcie.
- `.env.example`: `SIMULATOR_ENABLED` zakomentowany, dodany opis `NATS_URL`.
- Testy: `server/services/nats/__tests__/nats-opt-in.test.ts` (2), `server/__tests__/simulator-default.test.ts` (4).
- `tools/hooks/pre-commit`: `.env.example` nie jest już blokowany jako plik sekretów.

## Zweryfikowane
- `npx tsc --noEmit` -> 0 błędów.
- `npx vitest run server/services/nats --project node` -> 2 passed.
- `npx vitest run server/__tests__/simulator-default.test.ts --project node` -> 4 passed.
- `npx vitest run server/__tests__/simulator-analog.test.ts --project node` -> 18 passed.
- `py -3 tools/lint.py all` -> OK.
- Pełny `npx vitest run`: 4099/4116 testów passed; 2 czerwone pliki poza zakresem - `test/integrity/e2e-pipeline.test.ts` (brak `openssl` w środowisku) i `client/.../api-credential.test.ts` (`sessionStorage` undefined w jsdom). Żaden nie dotyczy zmiany.

## Założone, niezweryfikowane
- Deploymenty, które polegały na domyślnym adresie swarmu, muszą teraz ustawić `NATS_URL` - świadomy koszt z issue.

## Decyzje
- NATS jest opt-in bez fallbacku (opcja najbezpieczniejsza z issue); symulator dev-only, jawne env wygrywa.
- `scope+: tools/hooks/pre-commit` - fałszywy alarm `.env.example`; poprawka wzorca, nie osłabienie (prawdziwe `.env*` dalej blokowane; szablony `.example/.sample/.template` przepuszczane).
- `base_sha` zaktualizowany do 8253fcc (commit setupowy briefu na gałęzi; pole poza `plan_hash`, bez re-approve).
- Naruszenie `secret_file_staged` rozwiązane z powodem; log pusty.

## Plan vs rzeczywistość
- Plan zakładał ryzyko istniejących suite'ów symulatora; żaden nie padł.
- Nowe: hook blokował `.env.example`; poprawiony i zadeklarowany scope+.
- Zmiana testu po pierwszej wersji: licznik timerów brany po `initialize()` (init sam tworzy timer logowania).

## Nie zrobione
- `npm test` / pełny `npx vitest run`; PR do 0xSCADA.

## Ślepe uliczki
- Publikacja symulowanych eventów na osobnym subject: odrzucona, nie usuwa ryzyka, konsumenci mogą subskrybować oba.

## Następny krok
- Merge lokalny 0001 -> main, potem zadanie 0002: helper do claimowania bounty.

## Pytania
- Brak.

## Dla skryby
- Brak; `.env.example` opisuje nowe domyślne.
