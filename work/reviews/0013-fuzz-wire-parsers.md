---
id: stream-0013-fuzz-wire-parsers
type: review
status: final
owner: reviewer
stream: "0013"
task: "0013"
verdict: pass
reviewed_sha: a592279844ae6273853e7ac5f5e06cafaebbdb05
milestone: M1
intent_refs: [I-001]
updated: 2026-12-18
---
# Review stream-0013 (fuzz-wire-parsers)

Legenda: `[x]` = sprawdzone przeze mnie w tej sesji (kod/diff/git); `[~]` = nie powtorzone wykonawczo - oparte na analizie statycznej i receiptach handoffu.

## Werdykt
`pass` na podstawie niezaleznej analizy calego diffu `272d17317..7bdcda419` (1 nowy plik, +550 linii, jeden commit) i statycznego sprawdzenia kontraktow fuzzowanych parserow. Suite jest structure-aware i ograniczony (payload linku <= 250, fragment <= 1024, <= 16 segmentow, chunk <= bound czytnika), SEED/NUM_RUNS sa w kodzie, a asercje testuja realne niezmienniki z JSDoc (no-throw, spojnosc z LENGTH, round-trip, prefix nigdy nie dekoduje, bufor czytnika ograniczony), nie tautologie. Zastrzezenie: komend `npx ...` nie moglem uruchomic w tej sesji - shell reviewera (`.opencode/agents/reviewer.md:8-18`) dopuszcza tylko odczytowe git, `tools/*` i `py -3 tools/test-runner.py`, a `test-runner` odrzuca tokeny `npx` (3x REJECTED, 0 wykonanych). Kryteria wykonawcze sa wiec `[~]` (receipty handoffu + analiza statyczna), nie `[x]`; nie traktuje odrzucen jako wykonawczego pass. To ograniczenie sesji review, nie wadliwosc strumienia - testy sa uruchamialne (worker je uruchomil), tylko nie z tego sandboxa.

## Problem-first
- Objaw z zadania: brak pokrycia fuzz na parserach wire DNP3 - `fast-check` uzywany tylko w 3 suite'ach (api-gateway, api-input-validation, crypto), zadne z 46 plikow testow protokolow go nie uzywalo (task:34-35).
- Dowod, ze zniknal: nowy `server/__tests__/fuzz/dnp3-link-layer.fuzz.test.ts` (550 linii, 23 properties) cwiczy `parseLinkHeader`/`extractPayload`/`buildLinkFrame`/`buildResponseControl`, `segment`/`TransportReassembler` i `Dnp3LinkFrameReader`. Statycznie potwierdzilem, ze property nie sa tautologiami: np. `extractPayload never accepts a proper prefix` (:232-240) tnie poprawna ramke na kazdym offsecie i wymaga `null`; `single-octet corruption from the header CRC onwards` (:218-230) psuje dokladnie jeden oktet poza 8-oktetowym naglowkiem i wymaga odrzucenia; round-trip transportu (:296-318) sklada fragment z powrotem i porownuje bajty.
- Czy zmiana tylko dodaje funkcje? To zadanie test-only: dodaje pokrycie, nie zmienia parserow. Brak zmian produkcyjnych jest OK - fuzz nie znalazl buga wymagajacego naprawy (task:46 STOP tylko przy counterexample wskazujacym plik poza scope).

## Zgodność z klauzulami
| Klauzula | Ocena | Dowod |
|---|---|---|
| I-001 | zgodna z zastrzezeniem | Zadanie z `agent ready` (#62) przeszlo plan -> critic (F-0015) -> approve `T-20261218-004` (task:27-29) -> commit `7bdcda419` -> handoff lintera; `tools/lint.cmd task --ready 0013` -> `lint task: OK` (plan_hash zgodny, approval istnieje). Bez push/PR/claim. Dowod testowy [~] - nie powtorzony w tej sesji (npx odrzucone); receipty w handoff:18-20. |

## Kryteria ukonczenia
- [~] `npx vitest run server/__tests__/fuzz/dnp3-link-layer.fuzz.test.ts --project node` - npx odrzucone przez test-runner (allowlista: `py -3`, `python`, `pytest`, `ruff`, `node`, `npm test`); handoff:18 deklaruje 23 passed, duration 1.76 s. Statycznie: plik ma dokladnie 23 `it(` i 22 uzycia wspolnego `fuzz()` (ostatni `it` to zwykly `expect`), SEED=20261218 (:55) i NUM_RUNS=200 (:57) przekazywane w kazdym `fc.assert` (:69-71). Plik jest w projekcie `node` (vitest.config.ts:35-38).
- [~] mutacja "zebow" - nie odtworzona (nie moge uruchomic testow); opis wiarygodny statycznie: przy usunieciu `header.length < 5` (server.ts:224) czytnik policzy `userDataLen = -5`, `blocks = Math.ceil(-5/16) = -0`, `total = 5` i wyemituje 5-oktetowa smieciowa ramke przed prawdziwa; nazwana property :504-528 padnie na `frames` length lub `rejectedHeaderCount` (dokladnie ta asercja :522-524). Counterexample `[0, {control:0,destination:0,source:0,payload:[]}]` to minimalny przypadek: LENGTH=0 i pusta ramka. Handoff:19 deklaruje przywrocenie pliku.
- [~] `npx vitest run server/protocols/dnp3-outstation --project node` - odrzucone; handoff:20 deklaruje 265 passed / 15 plikow (= baseline). Statycznie arytmetyka sie zgadza: w `__tests__` jest 15 plikow testowych, a zliczone deklaracje `it(s`/`test(` = 263, w tym 1 `test.each` z 3 przypadkami -> 263 - 1 + 3 = 265.
- [~] `npx tsc --noEmit` - odrzucone; handoff:20 deklaruje exit 0. Uwaga: `tsconfig.json:36-43` wyklucza `**/*.test.ts`, wiec zielony tsc nie type-checkuje nowego pliku - typy suite sprawdzone tylko statycznie (uzyte typy `fc.Parameters`/`fc.IProperty` istnieja w fast-check ^3.23.2).
- [x] kazdy counterexample zapisany jako nazwany regression test (albo bug + STOP) - harness nie znalazl counterexample'y w kodzie produkcyjnym; jedyny "counterexample" pochodzi z celowej mutacji i odpowiada mu nazwany test :504-528. Zbiorczo: brak zaleglych counterexample'y do zapisania.
- [x] konwencja w naglowku suite i `work/notes/0013-fuzz-conventions.md` - naglowek :10-23 odwoluje sie do notatki; notatka istnieje (15 linii, boundy, seed, kontrakt pustego segmentu, budzet 30 s, zebra, polityka counterexample).
- [x] seed, numRuns i wall-clock w handoffie - handoff:16 (SEED=20261218, NUM_RUNS=200) i :18 (wall-clock 4.5 s). Wartosc wall-clock [~] - nie zmierzona przeze mnie.

## done_when milestone'a
M1 (E1): to jedno z 13 zadan; jego wklad (fuzz rodziny DNP3 link-layer z deterministycznym harnessem i notatka konwencji, bez push/PR) jest oceniony tutaj. Pelny done_when milestone'a nie jest przedmiotem pojedynczego review.

## Regresje
- Diff wylacznie dodaje plik testowy - zero zmian w kodzie produkcyjnym, wiec nie ma mechanizmu regresji poza samym suite. `server/protocols/dnp3-outstation` nie zawiera nowego pliku (inny katalog), wiec druga komenda kryteriow nie moze sie od tej zmiany pogorszyc.
- Nowy plik jest wlaczony do projektu `node` wzorcem `server/**/*.test.ts` (vitest.config.ts:36), wiec wejdzie do pelnego unit run.
- Brak nowych zaleznosci - `fast-check` juz jest w devDependencies (package.json:71).

## Scope creep
- Brak w diffie: `git diff --name-status 272d17317..7bdcda419` -> `A server/__tests__/fuzz/dnp3-link-layer.fuzz.test.ts` - plik jest w scope (task:11). Zero sekretow, zmian CI, schematu, parserow.
- Worktree wt-0013 nie jest czysty: `git status --porcelain` -> `?? tools/`, `?? work/` - lokalne nieśledzone kopie dla hooka pre-commit (handoff:24), nie wchodza do galezi ani do reviewed SHA. Do posprzatania, nieblokujace.
- Protocol root: pre-existing `M tools/run-main.ps1`, `M work/events/...`, `M work/state/...` i untracked artefakty innych strumieni (handoffy/review/taski/transkrypty 0005-0013) - zadne nie pochodza z tej sesji; jedyny moj zapis to ten plik.

## Uczciwosc handoffu
Wyrywkowo sprawdzone:
- `sha: 7bdcda419` (handoff:10) = `git rev-parse HEAD` w wt-0013 -> `7bdcda41925b3e066cddb000911d450a3ed4bf5a` ✓.
- "23 properties" (handoff:16) = 23 `it(` w pliku ✓.
- "15 plikow / 265 passed" (handoff:20) = 15 plikow testowych i 263 - 1 + 3 = 265 deklaracji ✓ (statyczna arytmetyka; samego przebiegu nie powtorzylem).
- Boundy (handoff:16) = :60-66 (250/1024/16/READER_BOUND=292) ✓; seed/numRuns w kodzie ✓.
- `tsc exit 0` (handoff:20) - [~] nie powtorzone; dodatkowo nie obejmuje plikow testowych.
- wall-clock 4.5 s, 1.76 s, "265 passed" - [~] tylko receipty; brak oznak nieprawdy (arytmetyka i struktura sie zgadzaja).
- Mutacja (handoff:19) - [~] nie odtworzona; opis wiarygodny (patrz Kryteria).

## Uwagi (kolejnosc waznosci)
1. [ograniczenie sesji] Nie moglem wykonac zadnej komendy kryteriow: `npx`/`node` poza allowlista shella reviewera, a `py -3 tools/test-runner.py --task 0013` -> 3x `REJECTED: npx ...` (0 wykonanych). Werdykt opiera sie na analizie statycznej i receiptach handoffu; jesli main wymaga wykonawczego potwierdzenia, musi je przebic sam przed merge.
2. [nieblokujace, dowod] `npx tsc --noEmit` nie sprawdza nowego pliku - `tsconfig.json:39-41` wyklucza `**/*.test.ts`; zielony tsc nie mowi nic o typach suite.
3. [nieblokujace, test] W pierwszej property czytnika (:405-424) zachowanie overflow jest weryfikowane tylko warunkowo (`if (overflow)`); czy sciezka zostanie trafiona zalezy od rozkladu generowanych chunkow przy danym seedzie. Deterministycznie pokrywa ja istniejacy unit test `frame-reader.test.ts:152-160`, wiec luki nie ma, ale property samo nie wymusza overflow.
4. [drobne] Najslabsze asercje: `dnp3Crc` (:137-146 - tylko zakres 16-bit i determinizm) oraz `accept() never throws...` (:382-397 - sprawdza FIN tylko gdy fragment zostal zwrocony). Reszta properties ma realne zeby.
5. [drobne, higiena] Untracked `tools/` i `work/` w worktree (handoff:24) - nie wplywaja na galez, ale warto sprzatnac przed merge.

## Dowody wykonane (komendy + wyniki)
Moje w tej sesji:
- `git rev-parse HEAD` (wt-0013) -> `7bdcda41925b3e066cddb000911d450a3ed4bf5a`
- `git diff --name-status 272d17317..7bdcda419` -> `A server/__tests__/fuzz/dnp3-link-layer.fuzz.test.ts`
- `git diff --stat 272d17317..7bdcda419` -> `1 file changed, 550 insertions(+)`
- `git log -1 --format=%B` -> `test(fuzz): structure-aware DNP3 link-layer fuzz suite (#62)` + `Task: 0013`
- `git diff --check 272d17317..7bdcda419` -> brak wyjscia (exit 0)
- `git rev-parse 272d17317` -> `272d17317411e6d198a2a82dd5d20f84357db87e` (= base_sha z task:24)
- `git status --porcelain` (wt-0013) -> `?? tools/`, `?? work/`
- `py -3 tools/test-runner.py --task 0013 --dry-run` -> 3x `REJECTED` (npx), 6x `POMIN`, 0 wykonanych
- `tools/lint.cmd task --ready 0013` -> `lint task: OK`
- `tools/lint.cmd handoff work/handoffs/0013-fuzz-wire-parsers.md` -> jedyny blad: `sha '7bdcda419' nie jest przodkiem HEAD` (protocol root stoi na innym branchu - znane, oczekiwane; innych bledow brak)
- `tools/lint.cmd review work/reviews/0013-fuzz-wire-parsers.md` -> `lint review: OK`
- Proby `npx --no-install vitest run ...` i `node --version` -> `Permission denied: shell` (poza allowlista reviewera)
- `git status --porcelain` (protocol root) -> pre-existing zmiany innych strumieni (patrz Scope creep)

Nie powtorzone wykonawczo (tylko receipt handoffu): vitest fuzz suite, vitest dnp3-outstation, tsc, mutacja zebow, wall-clock.

## Addendum
- 2026-12-18: `reviewed_sha` zaktualizowany `7bdcda419` -> `a59227984` po rebase galezi `task/0013-fuzz-wire-parsers` na lokalny main `118e15a0b`; tresc kodu bez zmian - blob fuzzowego pliku identyczny w obu commitach (`0734869d033bd4acfc7296377f664cfaf6209ff6`), `git diff 7bdcda419 a59227984 -- server/__tests__/fuzz/dnp3-link-layer.fuzz.test.ts` puste, a `git diff --stat a59227984^ a59227984` to nadal tylko `server/__tests__/fuzz/dnp3-link-layer.fuzz.test.ts | 550 +`. Werdykt bez zmian: `pass`.
