---
name: update-inbox
description: Użyj gdy musisz zadać userowi pytanie blokujące pracę (main, na podstawie raportów subagentów) albo odnotować odpowiedź. Format pytania, statusy, walidacja.
---
## Kiedy pytać
- Twarda blokada (nowe zależności, architektura, decyzja produktowa), niespójność INTENT/PLAN/ROADMAP, niejasny priorytet milestone'a, plan-defect zmieniający kryteria.
## Kiedy NIE pytać
- Decyzje implementacyjne w granicach zadania (decyduj, zapisz w handoffie). Drobne scope+ (zgłoś w handoffie).
## Format
Dopisz do ops/inbox.yaml: id (Q-NNN), from, task, question, options (2-4), asked, status: open. Pytania zbieraj i zadawaj userowi w jednej wiadomości.
## Odpowiedź
User (lub main cytując jego wypowiedź): status: resolved + answer + resolved + resolved_by.
Rozwiązane pytania przenoś do `ops/inbox-archive.yaml`; aktywny inbox trzyma tylko `status: open`.
Main czyta inbox na starcie sesji i odblokowuje zadania (planowanie, jeśli odpowiedź zmienia plan).
## Walidacja
tools/lint milestone po edycji.
