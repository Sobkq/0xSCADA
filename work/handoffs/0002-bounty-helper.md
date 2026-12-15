---
id: 0002-bounty-helper
type: task
status: final
owner: main
mode: work
milestone: M1
stream: "0002"
intent_refs: [I-001]
sha: 9912eba
model_used: opencode-go/subq-savant-1.4-free
docs_status: n/a
updated: 2026-12-15
---
## Zrobione
- `server/services/bounty/index.ts`: typy API (zod), `splitSections`, `parseIssue`, `extractCommands`, `extractRepoPaths`, `staleReferences`, `buildClaimComment`, `postGuard`.
- `server/services/bounty/cli.ts`: `list`, `show`, `check`, `draft` (zapis do `work/bounty/`), `claim` (dry-run; post tylko `--post --yes` + `GH_TOKEN`).
- `server/services/bounty/__tests__/bounty.test.ts`: 14 testów bez sieci.
- `.gitignore`: `work/bounty/` (drafty z walletem nie trafiają do repo).

## Zweryfikowane
- `npx tsc --noEmit` -> 0 błędów.
- `npx vitest run server/services/bounty --project node` -> 16 passed (2 pliki).
- Pełny `npx vitest run` -> 4115/4132 passed; te same 2 środowiskowe pliki co w 0001 (brak `openssl`, `sessionStorage` w jsdom), bez regresji.
- `py -3 tools/lint.py all` -> OK.
- Smoke live read-only: `list` -> brak agent ready; `check 738` -> wszystkie ścieżki istnieją; `show 738` -> tytuł + URL.

## Założone, niezweryfikowane
- `claim --post` nie był testowany live (zakaz wysyłki na GitHub w tym przebiegu); bramka przetestowana jednostkowo.
- Gdy brak `AGENT_WALLET_ADDRESS`/`--wallet`, draft ma placeholder `0x<wallet>` - nie zgaduję adresu.

## Decyzje
- Lokalizacja `server/services/bounty/`: root `tsc` i root vitest faktycznie sprawdzają ten katalog; `cli/` ma osobny toolchain.
- Claim domyślnie dry-run z potrójną bramką (`--post`, `--yes`, token); token tylko z env i nigdy w payloadzie.
- DCO sign-off i `Task: 0002` na commicie kodu (konwencje 0xSCADA i stocka).

## Plan vs rzeczywistość
- Dwa testy poprawione po pierwszym uruchomieniu: regex ścieżek słusznie łapie też katalogi z komend „Prove it" (`server/services/nats`); poprawiłem oczekiwania, nie kod.
- Review runda 1 (verdict pass z uwagami): dodany `bin.ts`, by CLI dało się importować w testach; test `claim` bez flag = jeden GET, zero POST. `PATH_RE` zna teraz tools/docker/ops/library i .py/.sh/.html. `check` ogranicza ścieżki do roota repo. `draft` nie nadpisuje bez `--force`. Usunięte martwe `issueNumber`.

## Nie zrobione
- Integracja komendy z oficjalnym `cli/` 0xSCADA.
- Realne wysłanie claima.

## Ślepe uliczki
- `cli/` integration odrzucona w tym przebiegu: osobne node_modules i tsconfig, więcej ceremonii niż wartości E2E.

## Następny krok
- Merge 0002, potem backlog z audytu 0xSCADA (DCO na commitach pomocniczych, scope-check w bramce, namespace ops) - do decyzji usera.

## Pytania
- Brak.

## Dla skryby
- Brak; README CLI nie zmieniany.
