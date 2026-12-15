---
name: consult-library
description: Użyj, zanim sięgniesz do internetu albo zgadniesz - repo ma user-owned bibliotekę zweryfikowanej wiedzy (library/), z mapą w library/INDEX.md.
---
## Kiedy
- Pytanie o fakt, API, wersję, język, narzędzie, którego możesz nie znać.
- Przed web search, jeśli temat może być w bibliotece.

## Jak
1. Przeczytaj `library/INDEX.md` (mapa: grupy, tytuły, tagi, status, opis). Nie czytaj całej biblioteki.
2. Wybierz 1-3 wpisy dopasowane grupą/tytułem/tagami do pytania.
3. Czytaj tylko wybrane pliki. Cytuj ścieżkę (np. `library/python/asyncio.md`) w handoffie/raporcie.
4. Sprzeczność z kodem repo: kod wygrywa; zapisz rozbieżność w handoffie.

## Zaufanie
- `status: verified` + opis = mocne.
- `draft`, `_drafts/**`, brak opisu = niepewne; nie twierdź, że aktualne.
- Nie edytuj `library/**` bez zadania. Nową wiedzę zaproponuj jako `library/_drafts/<slug>.md` albo wpis w handoffie.

## Czego nie robisz
- Nie importujesz plików i nie zmieniasz opisów/statusów - to user.
- Nie traktujesz biblioteki jako źródła sekretów/kluczy - ich tam nie ma.
