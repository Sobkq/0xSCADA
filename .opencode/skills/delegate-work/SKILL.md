---
name: delegate-work
description: Użyj w trybie PRACA, gdy main zleca pracę workerowi/folkowi i gdy odbiera raport. Zawiera brief, rejestr forków, checklistę i zasady odbioru.
---
## Krok 0 (obowiązkowy)
- Normalnie: `tools/lint task --ready NNNN` musi zwrócić 0 (zatwierdzone, hash zgodny). Nie przechodzi = nie zlecaj, wróć do PLANOWANIA.
- Plan ataku w zadaniu jest aktualny (Hipoteza, Ryzyka, Pierwszy dowód). Brak albo nieaktualny = wróć do PLANOWANIA.
- Wyjątek STABILIZACJA (tylko gdy aktywny w `ops/user-messages.md`): dopuszczalny mini-brief `STAB-YYYYMMDD-NN` (zakres, kryterium done, ryzyko) bez udawania `task --ready`. Nie używaj wyjątku dla feature work.

## Przed delegacją (aktywność + bramka)
- Wybierz model workera **wyłącznie z `worker_pool`** w `ops/models-policy.yaml` (`py -3 tools/set-models.py --pool-show`): dopasuj zadanie do tieru i opisu charakterystyki napisanego przez usera. Nigdy spoza puli; provider musi być na `provider_allowlist` (user: opencode-go).
- Zarejestruj stan delegacji: `py -3 tools/activity.py write --session <worker_session_id> --role worker --parent <main_session_id> --model <model> --state running --event delegated`
- Bramka (0 tokenów): `py -3 tools/model-watch.py --pre-delegation --activity work/state/activity.jsonl --no-cli`
- Jeśli bramka wykryje exhausted/hung → NIE deleguj; eskaluj do inboxu/main.
- Jeśli timeout (worker nie raportuje w czasie z profilu modelu; domyślnie 5 min) → `py -3 tools/model-watch.py --check-hung --activity work/state/activity.jsonl` → jeśli hung → eskaluj.

## Fork i brief
- Rejestr: `py -3 tools/fork.py request --parent F-0000 --agent worker --purpose "..." --scope "src/**" --mode warm`, potem `py -3 tools/fork.py spawn F-NNNN --brief-file <plik>`.
- `--purpose` = hipoteza + slice z planu ataku; nigdy sama nazwa zadania.
- Deep: poproś critic o mikro-review planu przed spawnem workera; `changes` = popraw plan, `fail` = PLANOWANIA.
- Rodzic nie kończy z otwartymi dziećmi: `py -3 tools/fork.py check --parent F-0000`; odbiór: `fork.py join F-NNNN`.
- Brief (samowystarczalny): `NOWA sesja subagenta` albo `FOLLOW-UP (ta sama sesja, sessionID)`.
- Ścieżki podawaj pełne, do PLIKÓW, nigdy do katalogów. Windows/PowerShell: `Set-Location <ścieżka>`.
- Current focus: wklej blok „Current focus” z `work/state/STATE.md` (`py -3 tools/state.py --focus`) + ścieżki `work/state/STATE.md` i `ops/PLAN.md`.
- Plan ataku: `PLAN ATAKU: sekcja w zadaniu NNNN - przeczytaj przed kodem` (nie duplikuj treści).
- Szablon: `templates/context-packet.md`: PROBLEM / CEL / CZYTAJ NAJPIERW / NIE CZYTAJ / ZAKRES / POZA ZAKRESEM / KRYTERIA / DOWODY / FORMAT RAPORTU / BUDŻET.
- Model: podaj jawnie w briefie. Nie pozwól, by subagent dziedziczył `<provider>/<model>`.
- Stan repo: `git status --short` + które pliki poza scope są brudne.
- `NOWA sesja`: nowe zadanie albo kontekst rodzica nie jest potrzebny. `FOLLOW-UP`: tylko gdy ta sama sesja ma już potrzebny kontekst.

## Przed wysłaniem
- Brief samowystarczalny: odbiorca nie widzi Twojej rozmowy.
- `tools/scope-check --overlap` gdy dotyczy; scope rodzeństwa rozłączny.
- `git status --porcelain` czysty **albo** wyjątek STABILIZACJI: brudne pliki jawnie wymienione, poza scope, brak dotykania.
- Brudne wyłącznie ścieżki user-owned/generated (właściciele: AGENTS.md; np. `ops/models-watch-whitelist.yaml`, `work/costs/**`, `library/**`, `work/state/**`) = raport w briefie, nie blokada. Brudny kod = STOP.
- Jeden worker naraz. Wariant wg tier (fast/deep).

## Odbiór
1. Raportem jest wiadomość zaczynająca się od `Status:`. Wcześniejsze wiadomości to postęp.
2. `done` bez dowodu = `partial`. `tools/lint handoff` + porównaj diff ze scope. Plan porzucony bez powodu w „Plan vs rzeczywistość" = odeślij.
3. Uruchom testy/lint sam, gdy dotyczy.
4. Niezgodność: odeślij z konkretną uwagą. Maks 2 rundy, potem eskalacja.
5. `blocked: plan-defect` -> wróć do PLANOWANIA. Inne blocked: odpowiedz albo eskaluj.
6. Po odbiorze: `py -3 tools/activity.py done --session <worker_session_id> --result ok` (lub blocked/partial) i `fork.py join F-NNNN`.

## Wykrywanie wyczerpanego limitu (bez pollingu)
- Worker NIE zapisuje stanu (może być zawieszony). Rodzic (main) zapisuje.
- Jeśli worker nie raportuje w 5 min → main uruchamia `--check-hung` (0 tokenów, czyta plik).
- Jeśli hung → `--probe` (kosztowne, na żądanie) żeby potwierdzić wyczerpany limit.
- Raport trafia do `ops/inbox.yaml` (target_session = main).
