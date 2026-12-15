---
id: stream-0002-bounty-helper
status: final
verdict: pass
reviewed_sha: 9912eba
milestone: M1
intent_refs: [I-001]
updated: 2026-12-15
---
# Review stream-0002

## Werdykt
`pass`. Oba ważne zarzuty rundy 1 rozwiązane: `cli.ts` bez auto-runu (entry point w `bin.ts`), test `claim` bez flag dowodzi jednego GET i zera POST; `PATH_RE` zna tools/docker/library/ops i rozszerzenia spoza TS, z testem red-green. `tsc`, suite bounty i `lint all` zielone, scope-check OK; zostają drobne, świadomie przyjęte ograniczenia.

## Problem-first
- Objaw z zadania (`work/tasks/0002-bounty-helper.md:39`): ręczne claimowanie bounty i ryzyko wysłania claima z nieaktualnymi ścieżkami.
- Dowód, że zniknął: `main` bez `--post --yes` + tokena tylko drukuje treść (`server/services/bounty/cli.ts:207-216`), POST dopiero po `postGuard` (`:223-230`). Test `__tests__/cli.test.ts:16-29`: `main(["claim","738"], fakeFetch)` → dokładnie 1 wywołanie, `/issues/738`, `init?.method === undefined`. Entry point: `rg "main\(process.argv"` trafia tylko `bin.ts:8`. Stale-check: `extractRepoPaths` zwraca `tools/lint.py`, `docker/validator/hardhat.config.ts`, `ops/INTENT.md` (`bounty.test.ts:88-97`), wcześniej `[]` - red-green. `check` ogranicza ścieżki do roota repo (`cli.ts:173-178`).
- Czy zmiana tylko dodaje funkcję? To helper, ale adresuje konkretny objaw; dowód to testy, nie realny claim.

## Zgodność z klauzulami
| Klauzula | Ocena | Dowód |
|---|---|---|
| I-001 | zgodna | `npx tsc --noEmit` → exit 0; `npx vitest run server/services/bounty --project node` → 16 passed (2 pliki); `py -3 tools/lint.py all` → OK; `scope-check 0002` → OK; handoff zapisany. |

## Kryteria ukończenia
- [x] `npx tsc --noEmit` → exit 0
- [x] `npx vitest run server/services/bounty --project node` → 16 passed
- [x] `py -3 tools/lint.py all` → OK
- [x] `py -3 tools/lint.py task --ready 0002` → OK
- [x] `py -3 tools/scope-check.py 0002` → OK

## Regresje
Brak w uruchomionym zakresie. Pełny `npx vitest run` z handoffu (4115/4132) spójny arytmetycznie z 0001 (4116 + 16 bounty = 4132); 2 czerwone pliki to te same środowiskowe przypadki (brak `openssl`, `sessionStorage` w jsdom), nie dotyczą zmiany.

## Scope creep
Brak. `scope-check 0002` → OK bez ostrzeżeń; wszystkie pliki diffu w scope. Bez nowych zależności i sekretów; drafty w `work/bounty/` ignored.

## Uczciwość handoffu
Sprawdzone: 16 passed, `lint all` OK, `tsc` 0 błędów - prawda; pełny suite z liczbami spójny. „Założone" nazywa brak live-testa `claim --post` i placeholder walleta. `sha: 9912eba` wskazuje commit kodu (handoff `7732ece`); DCO i `Task: 0002` obecne.

## Uwagi (kolejność ważności)
1. `server/services/bounty/cli.ts:1-6` - drobne: nagłówek mówi „Entry point" i podaje uruchomienie `cli.ts`, a po wydzieleniu `bin.ts` to `bin.ts` jest wejściem. Do poprawy przy następnej zmianie w pliku.
2. `server/services/bounty/cli.ts:200-204` + `:173-178` - drobne: `draft --force` i zawężenie `check` do roota bez dedykowanych testów; `cli.test.ts` pokrywa claim dry-run.
3. `server/services/bounty/index.ts:32-33` - drobne, heurystyka: brak `.opencode/`, `templates/`, `work/`; malejący zwrot dalszego dopisywania.
4. `work/handoffs/0002-bounty-helper.md:29-30` - świadomie przyjęte: `claim --post` nietestowany live (zakaz wysyłki) i wallet jako placeholder; bramka pokryta jednostkowo, token nigdy w payloadzie.
