---
name: rotate-main
description: Użyj po zakończeniu strumienia, gdy user mówi "rotacja", albo gdy zbliżasz się do limitu kontekstu (profil rotacji modelu) — decyduje user. W OpenCode Desktop brak niezawodnego /exit; rotacja = przygotuj artefakty i poproś o nowy czat.
---
1. Domknij otwarte forki: `py -3 tools/fork.py check --parent F-0000`; każde dziecko `join` albo `abandon` z powodem. Rodzic nie kończy z otwartymi dziećmi.
2. Utwórz `work/handoffs/session-NNNN.md` (type: session, mode, `Następny krok` = jedno konkretne zdanie dla nowego maina, `Pytania` = co user musi zdecydować). Jeśli narzędzie dostępne: `py -3 tools/lint.py handoff <plik>`.
3. Próg rotacji: `py -3 tools/rotation.py --from-activity --session <id> --safe-boundary` (activity ma `compactions`). Jedna kompaktacja na sesję; kolejna granica kontekstu = rotacja. `rotate: true` → handoff teraz; `force: true` → dokończ bieżące narzędzie i rotuj.
4. Zapisz sukcesora: `py -3 tools/fork.py rotate F-0000 --handoff <handoff>`. Narzędzie bierze ciepłą bazę tego samego agenta, przenosi otwarte dzieci na sukcesora i odmawia bez handoffu albo świeżej bazy.
5. Zapisz/odśwież stan: `py -3 tools/state.py` (jeśli bezpieczne). Decyzję usera dopisz do `ops/user-messages.md`.
6. (Opcjonalnie) `New-Item -ItemType File -Force work/state/.rotate`.
7. Powiedz użytkownikowi dosłownie (Desktop):
   **„Otwórz nowy czat w tym samym workspace i wpisz: `kontynuuj. Czytaj work/state/STATE.md, ops/user-messages.md i ostatni work/handoffs/session-*.md. Następny krok: <1 zdanie>.`”**
   Nie polegaj na `/exit`. Nie zamykaj starego czatu, dopóki nowy nie potwierdzi odczytu handoffu.

## Pakiet rotacji (minimum)
- Co zrobione / co nie / blokery.
- Następny krok (1 zdanie).
- Pliki dowodowe (handoff, task, diff/status jeśli istotne).
- Sukcesor forka i przeniesione dzieci.

## Zasady
- Main rotuje się tak samo jak każda inna sesja; nie ma wyjątku „main zostaje”.
- Nie rotuj w połowie zadania workera; poczekaj na raport (chyba że awaria — wtedy zapisz stan i oznacz blocked).
- Przy długiej rozmowie ostrzegaj i proponuj rotację; decyzja usera.
- Brak wrappera/CLI: „otwórz nową sesję i przeczytaj `work/state/STATE.md` oraz ostatni `session-*.md` w `work/handoffs/`”.
