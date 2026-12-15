---
id: 0003-proposal-claim-policy
type: task
status: final
owner: main
mode: work
milestone: M1
stream: "0003"
intent_refs: [I-001]
sha: 7a74dfd
model_used: opencode-go/subq-savant-1.4-free
docs_status: n/a
updated: 2026-12-15
---
## Zrobione
- Zsynchronizowane z stocka: `tools/proposal.py`, `tools/proposal.cmd`, `tools/tests/test_proposal.py`, wpisy w `AGENTS.md` i `.opencode/agents/main.md`.
- `ops/proposals/P-0001.yaml`: propozycja zmiany `ops/DIRECTIVES.md` (polityka claim) - utworzona przez agenta, zatwierdzona refem `T-20261215-001`, zaaplikowana przez `tools/proposal.py apply`, nie ręcznie.
- `ops/DIRECTIVES.md`: claim wymaga jawnej zgody usera (`--post --yes` + token); domyślnie helper nic nie wysyła.

## Zweryfikowane
- `py -3 tools/tests/run.py test_proposal.py` -> 15 OK w instancji.
- `py -3 tools/lint.py all` -> OK.
- P-0001: `create` -> `show --diff` -> `approve T-20261215-001` -> `apply` -> treść DIRECTIVES zmieniona.

## Założone, niezweryfikowane
- `T-20261215-001` to standing consent dla całego E2E; user może chcieć osobnej zgody per propozycja - mechanizm to umożliwia (ref per zmiana).
- Bramka jest procesowa: main ma `shell allow *`, więc świadome obejście wykryje review/violations, nie kryptografia.

## Decyzje
- DIRECTIVES zmieniony przez propozycję, nie ręcznie - to jest E2E nowej drogi do user-owned.
- `scope`: `ops/DIRECTIVES.md` jest w scope zadania, ale zapis wykonał tool po zgodzie; targety zostają `edit deny`.

## Plan vs rzeczywistość
- Zgodnie z planem: sync -> test -> proposal -> approve -> apply -> lint.
- Brak zmian po review (przed review).

## Nie zrobione
- Realny claim bounty i PR.
- Powiadamianie usera o nowej propozycji poza `proposal list`.

## Ślepe uliczki
- Ręczna edycja DIRECTIVES: odrzucona, to jest problem, który rozwiązujemy.

## Następny krok
- Review, merge 0003, close. Backlog: przenieść poprawki adaptacyjne (hook .env, filtr ADR, DCO) do stock-folder.

## Pytania
- Brak.

## Dla skryby
- Brak; `ops/DIRECTIVES.md` jest user-owned i opisany w proposalu.
