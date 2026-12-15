---
id: "0003"
slug: proposal-claim-policy
stream: "0003"
status: ready
milestone: M1
intent_refs: [I-001]
type: infra
tier: deep
scope:
  - tools/proposal.py
  - tools/proposal.cmd
  - tools/tests/test_proposal.py
  - AGENTS.md
  - .opencode/agents/main.md
  - ops/DIRECTIVES.md
  - ops/proposals/**
  - work/tasks/0003-*.md
  - work/transcript/**
  - work/handoffs/**
  - work/reviews/**
  - work/state/**
  - work/events/**
  - ops/*.json
  - ops/log/**
out_of_scope:
  - server/**
  - shared/**
  - client/**
  - library/**
  - push do 0xSCADA, PR, claim bounty
  - sekrety
branch: task/0003-proposal-claim-policy
base_sha: eb6e1ac
depends_on: ["0002"]
approved_by: T-20261215-001
approved_at: 2026-12-15T12:49:07Z
plan_hash: sha256:81801017148489394cddef7901057d72ee9e63f09468eb5a28fea070e60d9a1a
updated: 2026-12-15
---
# Zadanie 0003: Proposal tool w instancji 0xSCADA i polityka claim

## Problem
- Objaw: instancja 0xSCADA nie ma mechanizmu `tools/proposal`, więc pliki user-owned nadal da się zmienić tylko ręcznie; `ops/DIRECTIVES.md` mówi „zakazane: claim bounty", a helper `claim` (zadanie 0002) potrafi go przygotować - polityka jest niejasna.
- Kogo boli: user i agent - nie wiadomo, czy claim jest dozwolony, a każda zmiana DIRECTIVES wymaga ręcznej edycji poza protokołem.
- Dowód rozwiązania: `py -3 tools/tests/run.py test_proposal.py` w instancji zielone; `ops/DIRECTIVES.md` zmienione przez `proposal create → approve T- → apply`, nie ręcznie; `py -3 tools/lint.py all` zielone.

## Cel
Zsynchronizować mechanizm propozycji do instancji 0xSCADA i użyć go do aktualizacji polityki claim w `ops/DIRECTIVES.md` - realny E2E nowej drogi do plików user-owned, bez pusha i PR.

## Plan ataku
- Hipoteza: jeśli instancja ma `tools/proposal`, a zmiana DIRECTIVES przechodzi create → approve(T-) → apply z kontrolą base hash, to adaptacja user-owned plików działa w realnym projekcie bez ręcznej edycji i bez oddania ownershipu.
- Alternatywy: (a) ręczna edycja DIRECTIVES - odrzucona, to jest problem; (b) tylko sync toola bez realnej zmiany - odrzucona, brak dowodu użycia; (c) zmiana ROADMAP zamiast DIRECTIVES - odrzucona, polityka claim jest dyrektywą.
- Ryzyka: standing consent (T- z 2026-12-15 obejmuje cały E2E - zostanie zapisane jawnie); testy stock w projekcie wymagają fixture helpers (są kopiowane razem z testem); scope-check zobaczy DIRECTIVES mimo `edit deny` (zadeklarowane w scope jako zmiana przez tool).
- Slice'y: 1) sync 4 plików toola i AGENTS/main wpisów, 2) test_proposal zielony, 3) proposal na DIRECTIVES + show diff, 4) approve T- + apply, 5) lint all.
- Pierwszy dowód: `py -3 tools/tests/run.py test_proposal.py` w instancji.
- Stop: jeśli test w instancji wymaga zmian w tools/lib/common.py poza scope - wróć do usera.

## Kryteria akceptacji
- [ ] `py -3 tools/tests/run.py test_proposal.py`
- [ ] `py -3 tools/lint.py all`

## Poza zakresem
- Realny claim bounty i PR.
- Zmiany w serwerze/kliencie/shared projektu.

## Pliki startowe
- `tools/proposal.py`, `tools/tests/test_proposal.py`
- `ops/DIRECTIVES.md` (tylko przez `tools/proposal.py`)

## Notatki
Zgoda usera: T-20261215-001 (wolna ręka) - standing consent dla całego E2E, jawnie deklarowany przy approve propozycji.
