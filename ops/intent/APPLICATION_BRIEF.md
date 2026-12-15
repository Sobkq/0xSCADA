---
id: BRIEF-0001
status: approved
owner: user
approved: 2026-12-15 T-20261215-001
supersedes: []
updated: 2026-12-15
---
# APPLICATION BRIEF v01: stock-folder jako narzędzie do pracy z 0xSCADA

## 1. Problem i wartość
- Objaw: 0xSCADA to duży istniejący projekt z własnymi konwencjami (AGENTS/CLAUDE/ADR/QE) i wieloma dokumentami; agent bez protokołu gubi intencję, powtarza czytanie i nie odróżnia „done" od deklaracji.
- Kogo boli: jednego człowieka prowadzącego projekt z wieloma agentami.
- Dowód rozwiązania: protokół zainstalowany, `tools/lint.py all` zielony, jedno zadanie z dokumentacji `agent ready` wykonane lokalnie z testami i review.
- Wartość: sprawdzić, czy stock-folder jest użyteczny jako repo do dostosowania pod konkretny projekt, a nie tylko jako szablon pustego projektu.

## 2. Użytkownicy i scenariusze
- U-01: user chce, żeby agenci samodzielnie brali zadanie z puli projektu i domykali je dowodami.
- S-01: Given sklonowane 0xSCADA When instaluję stock-folder Then lint przechodzi i biblioteka zna projekt.
- S-02: Given zadanie z `agent ready` When wykonuję je w sandboxie Then testy z issue są zielone i jest handoff + review.

## 3. Must-have
- M-01 Protokół zainstalowany w kopii projektu (kernel, role, skille, tools, ops, work).
  - Akceptacja: `py -3 tools/lint.py all` zielone.
  - Dowód: komenda + wynik.
- M-02 Biblioteka wiedzy projektu uzupełniona i konsultowalna.
  - Akceptacja: `py -3 tools/library.py list` pokazuje dokumenty 0xSCADA.
  - Dowód: lista + INDEX.
- M-03 Jedno przykładowe zadanie wykonane lokalnie z testami, bez PR.
  - Akceptacja: kryteria zadania 0001 zielone.
  - Dowód: `npx tsc --noEmit`, wskazany suite vitest, handoff, review.

## 4. Should / Could
- S-01: fork orchestration na żywo (ciepłe bazy, join) - nie w tym przebiegu.
- C-01: panel modeli - nie w tym przebiegu.

## 5. Non-goals
- Push do 0xSCADA, PR, claim bounty, płatności.
- Zmiany produkcyjne w 0xSCADA poza sandboxem.
- Zmiana polityki modeli usera.

## 6. Ograniczenia
- Windows, PowerShell, Node 26, TypeScript strict bez `any`, zero fikcyjnych danych.
- Pełny suite projektu może być ciężki; mierzyć i raportować.

## 7. Atrybuty jakości (mierzalne)
- niezawodność: brak regresji wskazanego suite; `tsc` czysty.
- bezpieczeństwo: brak sekretów w repo/logach.
- utrzymywalność: reguły stock mierzone przez E2E, nie dokładane na zapas.

## 8. Dane i integracje
- 0xSCADA: TypeScript/Express/Drizzle/PostgreSQL + SQLite dev fallback, kontrakty Solidity.
- Wiedza: docs projektu, AGENTS/CLAUDE, CONTRIBUTING, QE-METHODOLOGY, ADR-0021, drafty issues.

## 9. Interfejsy i kontrakty
- CLI stock: `tools/*.py`; CLI projektu: npm/npx; git lokalny.

## 10. Punkty rozszerzeń
- X-01 „praca nad istniejącym projektem" → instalacja protokołu na niepustym repo → status: needs-spike (ten przebieg jest spike'iem).

## 11. Ryzyka i niewiadome (spike)
- R-01: drafty `agent ready` mogą być nieaktualne → weryfikacja przed wyborem (potwierdzone: 10/10 nieaktualnych).
- R-02: kolizja `docs/decisions` z ADR projektu → filtr stockowych ADR w lint.
- R-03: ciężki `npm test` → wskazane suite + tsc, pełny suite jeśli budżet pozwoli.

## 12. Demo i kryteria akceptacji end-to-end
- demo: zadanie 0001 (issue #738) zaimplementowane w sandboxie, testy zielone, handoff i review zapisane, merge lokalny.
- bez wysyłania czegokolwiek do GitHuba.

## 13. Otwarte pytania
- Q-01: który issue wybrać? Odpowiedź: #738 (realny, otwarty; drafty agent-ready nieaktualne).

## 14. Zatwierdzenie
- kto: user (zgoda ogólna: „masz wolną rękę...", T-20261215-001)
- kiedy: 2026-12-15
- wersja: v01
