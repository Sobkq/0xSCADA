---
id: 0013-fuzz-wire-parsers
type: task
status: final
owner: worker
mode: work
milestone: M1
stream: "0013"
intent_refs: [I-001]
sha: a59227984
model_used: opencode-go/subq-savant-1.4-free
docs_status: n/a
updated: 2026-12-18
---
## Zrobione
- `server/__tests__/fuzz/dnp3-link-layer.fuzz.test.ts`: 23 properties dla link-layer (CRC/nagłówek/ramka), transportu (segment/reassembler) i `Dnp3LinkFrameReader`; SEED=20261218 i NUM_RUNS=200 w kodzie; boundy: payload ≤250, fragment ≤1024, ≤16 segmentów, chunk ≤ bound czytnika.
## Zweryfikowane
- Fuzz suite: 23 passed, duration 1.76 s (tests 451 ms), wall-clock 4.5 s.
- Mutacja "zębów" (niecommitowana): usunięte `header.length < 5` w `server.ts:224` → failuje dokładnie `a CRC-valid header with an impossible LENGTH is rejected, not emitted` (counterexample `[0, {control:0,destination:0,source:0,payload:[]}]`); plik przywrócony.
- `vitest run server/protocols/dnp3-outstation --project node`: 265 passed / 15 plików (= baseline). `tsc --noEmit`: exit 0.
## Założone, niezweryfikowane
- Tylko jedna mutacja zębów; mutacja walidacji długości bloku w `extractPayload` nie została sprawdzona.
## Decyzje
- Worktree bez `tools/` i `work/`: dla hooka `pre-commit` (`lint task --ready`) dołożyłem lokalnie nieśledzone kopie (`tools/lint.py` + `tools/lib`, `work/tasks/0013...`, `work/transcript/*`, `ops/ROADMAP.yaml`, `ops/INTENT.md`); nic nie weszło do commita, bez `--no-verify`. Brak scope+.
## Plan vs rzeczywistość
- Bez zmian zakresu; czytnik fuzzowany przy tightest bound 292 (nie 8192), by realnie ćwiczyć ścieżkę overflow.
- Rebase gałęzi 272d17317 → main (118e15a0b) na prośbę main: nowy sha a59227984, treść kodu bez zmian (pusty diff pliku fuzz); powód: bramka merge-task.
## Nie zrobione
- Push, PR, merge - poza zakresem; main robi review.
## Ślepe uliczki
- Brak.
## Następny krok
- Review `task/0013-fuzz-wire-parsers` (7bdcda419), potem merge-task.
## Pytania
- Do main: `lint handoff` z protocol root (main) jest czerwony tylko na ancestry sha (7bdcda419 nie jest przodkiem main); z worktree, gdzie HEAD = ten commit, lint przechodzi.
## Dla skryby
- Przenieść konwencję protokołową z `work/notes/0013-fuzz-conventions.md` do `docs/FUZZ_TESTING.md`, gdy 0006 zwolni `docs/**` (docs_status: n/a).
