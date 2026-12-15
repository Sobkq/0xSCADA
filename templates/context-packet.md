---
role: worker
session: NOWA            # NOWA | FOLLOW-UP <session-id>
task: "0006"
tier: deep               # fast | deep
model: <provider>/<model>
---
PROBLEM: <objaw / kogo boli / dowód rozwiązania>
CEL: <1-2 zdania>
PLAN ATAKU: sekcja w zadaniu <NNNN> - przeczytaj przed kodem (hipoteza / ryzyka / pierwszy dowód)

CZYTAJ NAJPIERW:
- work/tasks/0006-*.md
- <2-3 pliki z scope>
- <testy / 1 skill>

NIE CZYTAJ:
- inne handoffy i archiwum
- ops/PLAN.md, ops/INBOX.yaml, historia sesji

ZAKRES: <globs>
POZA ZAKRESEM: <globs>
KRYTERIA: <komendy>
DOWODY WYMAGANE: <co uruchomić i pokazać>
FORMAT RAPORTU: Status / Handoff / Dowody / Pytania
BUDŻET: 1 zadanie lub 40% okna
