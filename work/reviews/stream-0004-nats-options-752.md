---
id: stream-0004-nats-options-752
status: final
verdict: pass
reviewed_sha: dacc97036248ade0aadb8ca44dbf1907de714bbc
milestone: M1
intent_refs: [I-001]
updated: 2026-12-18
---
# Review stream-0004

Legenda: `[x]` = sprawdzone przeze mnie w tej sesji (kod/diff/git/lint); `[~]` = nie powtórzone przeze mnie, oparte na dowodach wykonawczych main albo na analizie statycznej.

## Werdykt
`pass` z uwagami nieblokującymi. Diff `dacc970` realizuje oba objawy z zadania: `natsConnectOptions(env)` dodaje `user`/`pass` wyłącznie gdy `NATS_USER` i `NATS_PASSWORD` są ustawione (bez parsowania URL), logi przechodzą przez `sanitizeNatsUrl`, a edge probe używa `127.0.0.1`. 6 nowych testów pinuje zachowania funkcji; istniejący `nats-opt-in.test.ts` nie traci ważności (dokładny oczekiwany `{servers}` nadal pasuje, gdy env credentials są puste). Zastrzeżenie: w tej sesji nie mogłem powtórzyć `npx tsc`/`npx vitest` (npx/node/npm poza allowlistą shella; `test-runner` odrzucił 3 tokeny `npx`). `py -3 tools/lint.py all` uruchomione przez test-runner w drzewie głównym czerwieni się wyłącznie z winy artefaktów innych strumieni - zero błędów dotyczących 0004.

## Problem-first
- Objaw z zadania: `NatsPublisher.connect()` przekazywał wyłącznie URL, więc edge łączył się anonimowo, a swarm odmawiał anonimowych publikacji na `scada.events`; `docker/edge/Dockerfile` probe'ował `http://localhost:5000/api/health`, co w Alpine (musl, `::1`) dawało fałszywe unhealthy, bo serwer słucha IPv4 (`server/index.ts:309-315`, domyślnie `0.0.0.0`).
- Kogo boli: operator edge - brak możliwości publikacji do swarmu i fałszywy alarm unhealthy.
- Dowód, że zniknął: `natsConnectOptions` (`server/services/nats/options.ts:20-31`) bierze `user`/`pass` tylko z env i tylko gdy oba niepuste; `connect()` używa tych opcji (`server/services/nats/index.ts:24-31`), a log sukcesu i błędu przechodzi przez `sanitizeNatsUrl` (`:33`, `:36`); probe to `http://127.0.0.1:5000/api/health` (`docker/edge/Dockerfile:61`); 6 testów w `server/__tests__/nats-options.test.ts`.
- Czy zmiana tylko dodaje funkcję? Nie - naprawia dwa konkretne objawy; publiczne API `connect()/publish()/close()` bez zmian, dochodzi jeden nowy moduł `options.ts`.

## Zgodność z klauzulami
| Klauzula | Ocena | Dowód |
|---|---|---|
| I-001 | zgodna z zastrzeżeniem | Zadanie zatwierdzone przez usera (`work/tasks/0004-nats-options-752.md:32-33`, T-20261215-001) i przeszło plan→kod→handoff→review lokalnie; `git log main..HEAD` = dokładnie 1 commit `dacc970` ("fix(nats): env credentials and IPv4 edge healthcheck"), zero push/PR/claim. Gotowość issue #752 ("agent ready") nie była re-weryfikowana w tej sesji (brak sieci) - opieram się na notatce zadania:72 i decyzji usera. |

## Kryteria ukończenia
- [~] `npx tsc --noEmit` - nie powtórzone (npx poza allowlistą shella; test-runner odrzuca token). Dowód main: EXIT 0. Statycznie: `NatsEnv` (wszystkie pola opcjonalne) przyjmuje `process.env`; `NatsConnectOptions` strukturalnie pasuje do `ConnectOptions` klienta (`servers: string`, `user`, `pass`).
- [~] `npx vitest run server/__tests__/nats-options.test.ts --project node` - nie powtórzone; dowód main: 6 passed. Statycznie: plik ma 6 bloków `it` (4 + 2), każdy pinuje zachowanie - patrz Uczciwość handoffu i Uwaga 3.
- [~] `npx vitest run server/services/nats --project node` - nie powtórzone; dowód main: 2 passed. Statycznie: `nats-opt-in.test.ts:49` oczekuje dokładnie `{ servers: 'nats://localhost:4222' }` - przy braku `NATS_USER`/`NATS_PASSWORD` `natsConnectOptions` zwraca dokładnie taki obiekt, więc brak regresji.
- [~] `py -3 tools/lint.py all` - uruchomione w tej sesji przez `test-runner --task 0004` w drzewie głównym: rc=1, ale wszystkie błędy dotyczą innych strumieni (handoffy 0005-0012: "sha nie jest przodkiem HEAD"; `stream-0011...md`: tabela klauzul nie pokrywa I-001). Zero błędów o 0004 (`lint task: OK`, handoff 0004 bez zarzutu). Dowód main: OK na czystym worktree `dacc970`.

## Regresje
- [~] Pełny node suite według main: nowy plik 6 passed, suite NATS 2 passed; brak nowych porażek.
- Statycznie: jedyny zmieniony punkt integracji to `connect()` - guard "brak NATS_URL → nie łącz" nadal przed `connect()`, `isConnected/publish/close` bez zmian (diff `index.ts` +10/−4 ok.), a `nats-opt-in.test.ts` bez modyfikacji nadal przechodzi (dowód main).
- Świadoma zmiana zachowania: log sukcesu to teraz zsanityzowany URL + ` as <user>`, log błędu nie zawiera już surowego URL - to poprawa (koniec wycieku userinfo do logów), nie regresja.

## Scope creep
- Brak. `git diff --stat main...HEAD`: `.env.example`, `docker/edge/Dockerfile`, `server/__tests__/nats-options.test.ts`, `server/services/nats/index.ts`, `server/services/nats/options.ts`, `work/events/events.jsonl`, `work/state/counters.json`, `work/tasks/0004-nats-options-752.md`. Wszystkie w `scope` zadania (work/state i work/events to pliki generowane przez narzędzia). Zero nowych zależności, zero zmian CI/schematu/współdzielonych modułów.
- Stan drzewa (`git status --porcelain` na końcu review): `M ops/inbox.yaml`, `M tools/run-main.ps1` (zmiany współbieżnych agentów, nie ze strumienia), `M work/events/events.jsonl`, `M work/state/counters.json`, `M work/state/violations-archive.log` (generowane przez narzędzia) oraz untracked artefakty koordynacji innych strumieni (handoffy 0005-0012, review 0005-0012, zadania 0005-0012, transkrypty). Drzewo jest współdzielone i zmieniało się w trakcie review (m.in. `STATE.md`, `ops/inbox.yaml`); żadna z tych zmian nie pochodzi z 0004. Zgłaszam zgodnie z regułą, werdykt dotyczy kodu strumienia. Moim jedynym zapisem jest ten plik review.

## Uczciwość handoffu
- "6 testów bez sieci" - potwierdzone (4 w `natsConnectOptions`, 2 w `sanitizeNatsUrl`; zero socketów/mocków sieci).
- "log sukcesu/błędu bez userinfo, z nazwą usera" - częściowo: nazwa usera tylko w logu sukcesu (`index.ts:32`); log błędu ma zsanityzowany URL, bez nazwy usera. Drobna nieścisłość sformułowania, nie fałszywa teza o krytycznym zachowaniu.
- "Dockerfile probe 127.0.0.1" - potwierdzone (`docker/edge/Dockerfile:61`).
- ".env.example opis NATS_USER/NATS_PASSWORD bez wartości" - potwierdzone (`.env.example:17` to komentarz, zero wartości).
- "tsc 0 błędów / 6 passed / 2 passed / lint all OK" - nie powtórzone przeze mnie (npx poza allowlistą; `lint all` w współdzielonym drzewie czerwony z winy innych strumieni); opieram się na dowodach main. Brak oznak nieprawdy.
- "NATS_PASSWORD nigdy do repo/logu" - potwierdzone: brak realnego hasła w diffie; jedyne wartości to fixture'y testowe `secret`/`urlpass`.

## Uwagi (kolejność ważności)
1. [nieblokujące, logi] Fallback `sanitizeNatsUrl` (`options.ts:40-42`) czyści tylko pierwszy fragment `//...@`. Dla stringu bez `//` (np. `user:pass@host:4222`, jeśli klient przyjmuje serwery bez schematu) zwraca oryginał - z hasłem. To dokładnie ta klasa ryzyka, przed którą funkcja ma chronić; warto dodać test fallbacku i np. `url.replace(/^[^@/]*@/, "")`.
2. [nieblokujące, semantyka] `options.servers` nadal zawiera userinfo, jeśli `NATS_URL` je ma, i jest przekazywane do `connect()`. Jeśli klient nats honoruje userinfo z URL, "credentials nigdy z URL" jest spełnione tylko na poziomie `options.user/pass`. Nie weryfikowałem zachowania klienta (node_modules poza zakresem review); rekomendacja: wyczyścić userinfo z `servers` albo udokumentować decyzję.
3. [nieblokujące, pokrycie testów] Brak testu logu `connect()` i fallbacku `sanitizeNatsUrl` - regresja przywracająca `${this.url}` do logu nie zostałaby złapana. `nats-opt-in.test.ts` nie czyści `NATS_USER`/`NATS_PASSWORD`: u dewelopera z tymi zmiennymi w shellu `expect(connect).toHaveBeenCalledWith({servers})` czerwienieje.
4. [drobne] `this.url = options.servers` w `connect()` (`index.ts:25`) jest redundantne z konstruktorem (`:20`) - martwy zapis, nie bug.
5. [ograniczenie sesji] Nie mogłem uruchomić `npx tsc`/`npx vitest`: shell allowlista odrzuca npx/node/npm, a `test-runner` odrzucił 3 tokeny npx z kryteriów. Ocena wykonawcza opiera się na dowodach main; analiza statyczna zgadza się z nimi.
