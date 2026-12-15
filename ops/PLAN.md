---
status: draft
updated: 2026-12-15
intent_refs: [I-001]
---
# PLAN

## Etapy
- **E1** Adaptacja stock-folder do 0xSCADA: instalacja protokołu w kopii projektu, biblioteka wiedzy projektu, jedno przykładowe zadanie (issue #738) wykonane i zweryfikowane testami (bez PR) - intent_refs: [I-001] - zaleznosci: brak

## Ryzyka
- R1: projekt ma wlasne AGENTS/CLAUDE i konwencje - mitigacja: zachowane jako docs, pogodzone w briefie.
- R2: projekt ma wlasne ADR w docs/decisions - mitigacja: lint waliduje tylko ADR stockowe (NNNN-).
- R3: pelny suite projektu jest ciezki - mitigacja: wskazane suite + tsc, pelny suite gdy czas pozwoli.

## Otwarte pytania
- Czy pelny 
pm test zmiesci sie w budzecie? Decyzja po baseline.
