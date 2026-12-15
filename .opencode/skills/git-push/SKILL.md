---
name: git-push
description: Użyj tylko jako main, gdy zadanie/strumień jest zakończony i zreviewowany. Wypycha trunk main. Nie używaj bez review pass.
---
## Warunki (wszystkie)
- Remote istnieje (`git remote -v`). Brak remote = STOP, nie udawaj pushu.
- W stabilizacji push wykonuje user, nie agent (wyjątek tylko jawnie zapisany w ops/user-messages.md).
- Push tylko z `main` (trunk). `task/*`: nie pushuj - najpierw merge do main.
- Review pass na aktualnym kodzie (verdict pass, brak zmian kodu od reviewed_sha) jest sprawdzany przez main przed merge, nie przez hook.
- Testy i lint przechodzą (uruchom sam). tools/state wykonany. violations.log bez nierozwiązanych.
- Gałąź zsynchronizowana z origin bez force push. Skan sekretów czysty.
## Kroki
1. `git push origin main`. Nigdy --force, nigdy --no-verify.
2. Jeśli chcesz PR: `gh pr create` (cel, milestone, link do review). gh niedostępny: zatrzymaj się, powiedz userowi.
## Najpierw zapytaj usera
Push na gałąź domyślną, usunięcie gałęzi, zmiana CI lub schematu danych.

## Przypomnienie
- Przed nowym zadaniem: `py -3 tools/push-check.py`; przy kodzie 3/4 przypomnij userowi albo rzuć ankietę (push teraz / później / kontynuuj bez pusha). Nie pushuj bez decyzji usera.
