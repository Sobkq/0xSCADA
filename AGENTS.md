# AGENTS.md — kernel protokołu pracy wieloagentowej

## Zasady
1. Pliki są pamięcią, sesje jednorazowe. Handoff to nowy krótki plik, nigdy rosnące podsumowanie.
2. Planowanie i praca to osobne tryby; praca startuje z zadania zatwierdzonego przez usera.
3. Jeden pisarz na artefakt.
4. Zakaz tylko bez uzasadnionej potrzeby; resztę łapią punkty kontrolne.
5. Każda odmowa wskazuje dozwoloną drogę.
6. Nic nie jest gotowe bez dowodu: test, diff, ścieżka.
7. Budżety: AGENTS ≤150, rola ≤60, STATE ≤60, DIRECTIVES ≤20, handoff ≤30, skill ≤80, brief ≤40.
8. Protokół egzekwują skrypty i hooki, nie pamięć agenta.
9. STABILIZACJA tylko gdy aktywna w `ops/user-messages.md` (zakres/czas/ryzyka); wyjątki jawne, bez naruszania L3.
10. Problem przed funkcją: zadanie i review nazywają objaw, kogo boli i dowód rozwiązania. Brak problemu = zadanie odrzucone.
11. Myśl przed pracą: deep task ma plan ataku (hipoteza, ryzyka, pierwszy dowód) przed kodem; brak = nie zatwierdzaj.

## Pętla
`PLAN → APPROVE → WORK → VERIFY → RECORD → ROTATE`.
- PLAN: cele, brief, zadania; zero kodu.
- APPROVE: `tools/approve` po „zatwierdzam” (transcript).
- WORK: jedno zadanie, jedna sesja, jeden worker.
- VERIFY: kryteria jako komendy; review przed push.
- RECORD: handoff + `tools/state`.
- ROTATE: przy progu modelu/kontekstu albo po zakończeniu.

## Właściciele
- user: `ops/ROADMAP.yaml`, `ops/DIRECTIVES.md`, `ops/user-messages.md`, polityka modeli (`ops/models-policy.yaml`, `ops/models-watch-whitelist.yaml`), `library/**`, runtime `work/costs/**`.
- user-owned zmienia tylko user albo agent przez propozycję: `tools/proposal` (create → zgoda `T-...` → apply). Bez zgody = odmowa.
- main: `ops/INTENT.md`, `ops/PLAN.md`, `work/tasks/**`, decyzje, push, merge, rotacja.
- worker: `src/**`, `tests/**` w scope; reviewer: `work/reviews/**`; scribe: `docs/**`; critic: nic (read-only).
- Konfiguracja (`.opencode/**`, `AGENTS.md`, `opencode.jsonc`, `templates/**`, `tools/**`): user albo zadanie STAB/`Config-Change`.
- Generowane (`ops/*.json`, `ops/log/**`, `work/state/**`): narzędzia, nie ręcznie.

## Role
- main: rozmowa, plan, zatwierdzanie, delegacja, review trigger, merge, push, rotacja.
- worker: jedno zatwierdzone zadanie. reviewer: niezależna ocena read-only. scribe: docs. critic: mikro-review jednego komponentu, read-only.
- Profile workera (fast/deep) to modele z `worker_pool` w `ops/models-policy.yaml`, nie osobne role; delegujący wybiera model wg zadania i opisów usera.

## Kontekst
- Paczka kontekstu (`templates/context-packet.md`), nie całe repo: CEL / CZYTAJ NAJPIERW / NIE CZYTAJ / ZAKRES / POZA / KRYTERIA / DOWODY / RAPORT / BUDŻET.
- Jedna sesja = jedna rola = jedno zadanie. `repo-map` przed szerokim szukaniem.
- Zawsze jawnie: `NOWA sesja subagenta` albo `FOLLOW-UP` (ta sama sesja, sessionID).
- `STATE.md` jest generowany. Nie edytuj ręcznie.
- Narzędzia: czytaj tylko wskazane w briefie; `tools/README.md` jest mapą, nie listą do przeczytania.
- Biblioteka wiedzy: przed web search sprawdź `library/INDEX.md` (skill `consult-library`); cytuj ścieżkę; `library/**` = user, bez edycji bez zadania.
- Subagent nie dziedziczy placeholdera modelu; model jawny albo blokada.
- Forki: rejestr `work/state/forks.json`, ciepłe bazy per agent, obowiązkowy join. Rodzic nie kończy z otwartymi dziećmi; wszystkie przejścia przez `tools/fork.py`.

## Dowód i done
- Done = kryteria przeszły + handoff zwalidowany + review pass na aktualnym kodzie + `docs_status` done/n/a + brak otwartych naruszeń.
- „Zweryfikowane” tylko co uruchomiono; „założone” jawnie; brak dowodu = partial.
- Raport ≤15 linii: Status / Handoff / Dowody / Pytania. Handoff ≤30 linii (`templates/handoff.md`, świeży plik).

## Git
- `main` = trunk; `task/NNNN-slug` = krótka gałąź; merge `--no-ff` przez `tools/merge-task` (bramka review). `stream` = etykieta logiczna (grupowanie zadań/review), nie gałąź.
- Przed nowym zadaniem: `tools/push-check`; jeśli coś czeka na push, przypomnij userowi albo rzuć ankietę (push teraz / później / kontynuuj bez pusha). Push zostaje decyzją usera.
- Conventional Commits + `Task: NNNN`. Cross-cutting: `Intent-Change` / `Plan-Change` / `Config-Change` / `Override`.
- Push po review, nigdy force; brak remote = STOP. Przed delegacją status względem HEAD/baseline (wyjątki STAB jawnie).
- Hooki są hamulcem, nie kłódką. Nie używać `--no-verify`.

## Blokady
- L0 konwencja; L1 doradcze (`violations.log`); L2 bramka (lint/hook) z jawnym `Override: powód` + zgoda dla ścieżek chronionych.
- L3 twarde: sekrety, force push, `--no-verify`, sudo, usuwanie danych, granice ról.

## Modele i rotacja
- Polityka usera: `ops/models-policy.yaml` + `ops/models/context-profiles.json`. `unknown` jest poprawne.
- Lista modeli ≠ dostępność/quota/działanie. Watchdog raportuje; nie zabija i nie zmienia modelu.
- Rotacja: kroki = przypomnienie, kontekst = brama; próg per model; jedna kompaktacja na sesję, potem rotacja (`tools/rotation.py`).
- Main też jest rotowany: `tools/fork.py rotate` przenosi dzieci do sukcesora; bez handoffu i transferu = odmowa.
- Desktop: brak `/exit`; nowy czat + „kontynuuj” + ścieżki.

## OpenCode V2
- `permissions`: lista `{action, resource, effect}`; wygrywa ostatnia pasująca; reguły roli po globalnych; L3 po `shell allow`.
- Nie używać pól legacy: `tools`, `maxSteps`, `temperature`, `permission`, `prompt`.
- ID skilla = katalog; ID agenta = ścieżka pliku. `instructions` ładuje `STATE.md` i `DIRECTIVES.md`.

## Indeksy
Skille: `docs/SKILLS.md` (generowany). Narzędzia: `tools/README.md`.

## Projekt
- Konwencje 0xSCADA: `docs/project-AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`; sandbox lokalny: zero push, zero PR.
