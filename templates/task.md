---
id: "0014"
slug: export-endpoint
stream: "0003"
status: ready           # draft | ready | in_progress | blocked | review | done | incomplete | cancelled
milestone: M2
intent_refs: [I-003, I-005]
type: code              # code | docs | infra
tier: deep              # fast | deep
scope:
  - src/export/**
  - tests/export/**
out_of_scope:
  - src/auth/**
branch: task/0014-export-endpoint
base_sha: <sha>
depends_on: []
approved_by: T-20261205-004     # ustawia tools/approve, nie edytuj ręcznie
approved_at: 2026-12-05T14:00:00Z
plan_hash: sha256:<hash>        # ustawia tools/approve
updated: 2026-12-05
---
# Zadanie 0014: Export endpoint

## Problem
- Objaw: <co dokładnie nie działa / boli>
- Kogo boli: <user / rola / proces>
- Dowód rozwiązania: <test, komenda albo ślad, który zniknie po naprawie>

## Cel
<jedno zdanie: co ma działać>

## Plan ataku
- Hipoteza: <co ma się stać prawdą, jeśli podejście jest dobre; dlaczego to rozwiązuje problem>
- Alternatywy: <co rozważaliśmy i dlaczego odrzucone; może być puste dla fast>
- Ryzyka: <co może pójść nie tak i jak to zobaczymy wcześnie>
- Slice'y: <kolejność najmniejszych przyrostów, każdy z dowodem>
- Pierwszy dowód: <najmniejszy test/komenda, która obali hipotezę>
- Stop: <kiedy przerwać i wrócić do PLANOWANIA>

## Kryteria akceptacji
- [ ] `pytest tests/export/test_endpoint.py -q` przechodzi
- [ ] `ruff check src/export tests/export` czysty

## Poza zakresem
- autoryzacja (osobne zadanie)

## Pliki startowe
- `src/export/service.py` (nowy)

## Notatki
