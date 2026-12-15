---
name: plan-work
description: Użyj w trybie PLANOWANIE, gdy main dostaje nowy cel i trzeba zamienić go w plan lub listę zadań. Nie używaj do wykonywania zadań.
---
TRYB: PLANOWANIE. Zero kodu, zero workerów.
## Kroki
0. Nowa aplikacja lub duża zmiana bez briefu: najpierw `shape-intent` i zatwierdzony `APPLICATION_BRIEF.md`.
1. Sformułuj problem: objaw, kogo boli, dowód rozwiązania. Brak problemu = nie planuj (problem-first).
2. Przeczytaj ops/INTENT.md, ops/PLAN.md, ops/ROADMAP.yaml, work/state/STATE.md. Skill repo-map.
3. Wypisz założenia i otwarte pytania. Main pyta usera (jedna wiadomość, update-inbox).
4. Podziel na zadania o rozłącznych scope.
5. Dla zadania wypełnij templates/task.md: problem, cel, plan ataku (hipoteza, ryzyka, pierwszy dowód), milestone, intent_refs, kryteria jako komendy, scope, out_of_scope, depends_on, tier.
6. `base_sha` = HEAD w chwili tworzenia gałęzi. Jeśli main poszedł dalej przed startem pracy, zaktualizuj `base_sha` w zadaniu, żeby `scope-check` nie dawał fałszywych alarmów.
7. Test podziału: brak sprawdzalnego kryterium = dziel dalej. Do kilku plików na zadanie.
8. ID przez tools/new-id. Zapisz work/tasks/ i pokaż plan userowi.
9. tools/lint task + tools/lint milestone do zielonego.
10. Zatwierdzenie: user mówi "zatwierdzam" -> main bierze tools/transcript last -> tools/approve --task NNNN --ref T-...
## Zasady
- Niezatwierdzony plan nie wchodzi do PRACY.
- Zmiana celu/kryteriów/scope po zatwierdzeniu = nowa zgoda usera i ponowny approve.
