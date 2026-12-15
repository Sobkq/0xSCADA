---
name: write-handoff
description: Użyj na końcu zadania, strumienia lub sesji main, przed zwróceniem raportu. Tworzy handoff według szablonu i waliduje go.
---
1. Worker: skommituj kod na task/NNNN-slug, zapisz SHA tego commitu. Brak commita: zgłoś `blocked`/`partial`; nie wpisuj fałszywego SHA.
2. Skopiuj templates/handoff.md do work/handoffs/ (task: NNNN-slug.md, strumień: stream-NNNN-slug.md, sesja: session-NNNN.md; ID z tools/new-id). Ustaw pole sha i model_used.
3. Twórz NOWY plik. Nigdy nie dopisuj do starego podsumowania ani nie rośnij istniejącego handoffu.
4. Wypełnij wszystkie sekcje (puste = "brak"). Treść ≤30 linii. Dla stream i session ustaw mode.
5. "Plan vs rzeczywistość": co się zmieniło względem planu ataku, dlaczego i z jakim dowodem (albo "bez zmian").
6. "Założone, niezweryfikowane": uczciwie, czego nie sprawdziłeś. "Zweryfikowane": tylko co uruchomiłeś i zobaczyłeś.
7. "Decyzje": także scope+ i plan-defect. "Dla skryby": zmiany wymagające dokumentacji albo "brak".
8. Zaktualizuj aktywność: `py -3 tools/activity.py done --session <worker_session_id> --result ok` (lub blocked/partial).
9. tools/lint handoff do zielonego.
10. Osobny commit chore(handoff). Raport końcowy ("Status:") wskazuje handoff.