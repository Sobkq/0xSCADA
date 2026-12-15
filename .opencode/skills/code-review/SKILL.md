---
name: code-review
description: Użyj jako reviewer, gdy oceniasz strumień przed pushem. Checklista, format werdyktu, zasady.
---
## Wejście
Zadania i handoffy strumienia, git diff <base>..HEAD gałęzi stream, milestone, intent_refs.
## Checklista (w tej kolejności)
1. Problem-first: czy zmiana rozwiązuje zadeklarowany problem (objaw + dowód), czy tylko dodaje funkcję? Brak dowodu = fail.
2. Kryteria z zadań: uruchom komendy. Niespełnione = fail.
3. Klauzule intent_refs: zgodna / naruszona / niesprawdzalna, z dowodem (plik:linia).
4. done_when milestone'a: spełnione?
5. Testy: nowe zachowanie ma test, który zawodzi bez zmiany i przechodzi ze zmianą.
6. Regresje: pełny zestaw testów i lint.
7. Scope creep: tools/scope-check + przegląd plików poza scope; sprawdź deklaracje scope+.
8. Higiena: sekrety, nowe zależności, zmiany CI/schematu bez zgody.
9. Uczciwość handoffu: wyrywkowo 2-3 pozycje z "Zweryfikowane".
10. plan_hash zadań zgodne z zatwierdzonymi (tools/lint task --ready).
## Wynik
work/reviews/stream-NNNN-slug.md z templates/review.md: verdict, reviewed_sha, uwagi wg ważności (plik:linia).
## Zasady
- Oceniasz diff, nie opowieść. Nie poprawiasz kodu. Nie commitujesz.
- Testów nie dało się uruchomić: fail, nigdy pass.
- Na końcu git status --porcelain: zmiany poza work/reviews/ = fail.
- Review dotyczy konkretnego kodu; po nowych zmianach w kodzie jest nieaktualne.
