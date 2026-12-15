---
id: stream-0003-proposal-claim-policy
status: final
verdict: pass
reviewed_sha: 7a74dfd
milestone: M1
intent_refs: [I-001]
updated: 2026-12-15
---
# Review stream-0003

## Werdykt
`pass`. To realne użycie mechanizmu, nie atrapa: `P-0001` ma pełną treść, poprawny base hash, zgodę `T-` i status applied, a `ops/DIRECTIVES.md` jest treścią zatwierdzoną w propozycji. Ownership zostaje u usera - target nadal `edit deny`, main dostał tylko `ops/proposals/**`. 15 testów OK, `lint all` OK, pełny suite 264 OK.

## Problem-first
- Objaw z zadania (`work/tasks/0003-proposal-claim-policy.md:44`): instancja nie ma `tools/proposal`, a DIRECTIVES mówi „zakazane: claim bounty" przy istniejącym helperze.
- Dowód, że zniknął: `proposal.py show P-0001 --diff` → brak różnic (DIRECTIVES == zatwierdzona treść); `list` → `P-0001 applied`. Hashe niezależnie: `base_sha256` = sha256 DIRECTIVES z `eb6e1ac`, `approved_content_sha256` = sha256 treści propozycji. `P-0001` ma `approved_by: T-20261215-001` i `applied_at`; ref istnieje w transkrypcie.
- Czy ownership zostaje u usera: tak - `main.md:13` daje edit tylko na `ops/proposals/**`; zapis targetu wykonało narzędzie po bramce. Apply bez zgody odmawia (testy `test_apply_requires_approval`, `test_approve_requires_existing_transcript_ref`).
- Czy zmiana tylko dodaje funkcję: nie, zmieniła realny plik user-owned przez nową drogę, bez ręcznej edycji.

## Zgodność z klauzulami
| Klauzula | Ocena | Dowód |
|---|---|---|
| I-001 | zgodna | `py -3 tools/tests/run.py test_proposal.py` → 15 OK; `py -3 tools/lint.py all` → OK; `py -3 tools/tests/run.py` → 264 OK (1 skipped); `scope-check 0003` → OK; `lint task --ready 0003` → OK. |

## Kryteria ukończenia
- [x] `py -3 tools/tests/run.py test_proposal.py` → 15 OK
- [x] `py -3 tools/lint.py all` → OK
- [x] `py -3 tools/tests/run.py` → 264 OK (1 skipped)
- [x] `py -3 tools/scope-check.py 0003` → OK
- [x] `py -3 tools/proposal.py show P-0001 --diff` → brak różnic

## Regresje
Brak. Pełny suite 264 OK, `lint all` OK, `scope-check` OK. Zsynchronizowane `tools/proposal.py` i test są bajt w bajt równe finalnej wersji ze stock-foldera. Budżety bez przekroczeń.

## Scope creep
Brak. `scope-check 0003` → OK bez ostrzeżeń. Wszystkie pliki diffu w scope: tool, testy, AGENTS, main.md, `ops/DIRECTIVES.md`, `ops/proposals/**`, rekordy `work/*`. Bez nowych zależności i sekretów.

## Uczciwość handoffu
„Zweryfikowane" prawdziwe: 15 OK, `lint all` OK, łańcuch create → show → approve T- → apply potwierdzony stanem P-0001 i hashami. Standing consent `T-20261215-001` i bramka procesowa (`shell allow *`) nazwane w „Założone". `sha: 7a74dfd` wskazuje commit kodu.

## Uwagi (kolejność ważności)
1. `ops/DIRECTIVES.md:4-5` - drobne: sprzeczność pre-existing - `push` i `PR` jednocześnie w „Wymaga zgody" i „Zakazane"; ujednolicić osobną propozycją (mechanizm istnieje).
2. `ops/DIRECTIVES.md:4` + handoff `:26` - drobne: zmiana osłabia zakaz claimu do „za zgodą"; zgoda pochodzi ze standing consent, nie z decyzji wprost o claim policy. User może w każdej chwili przywrócić zakaz kolejną propozycją.
3. `tools/proposal.py:171-178` - drobne: `show --diff` po apply nie drukuje nic (brak różnic); dodać komunikat „brak różnic" przy następnej zmianie toola.
