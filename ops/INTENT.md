---
status: approved
updated: 2026-12-15
---
# INTENT

## Cel
Dostosować stock-folder do pracy z projektem 0xSCADA: biblioteka wiedzy projektu, przykładowe zadanie bounty wykonane lokalnie i zweryfikowane testami, bez push i PR.

## Klauzule
- **I-001** (MUST) Protokół działa na realnym projekcie: zadanie z `agent ready` przechodzi od planu do dowodu testami w lokalnym sandboxie — src: T-20261215-001

## Poza zakresem
- push i PR do 0xSCADA
- claim bounty
- zmiany produkcyjne w 0xSCADA

## Kryteria sukcesu
- tools/lint all zielone
- przykładowe zadanie zielone na wskazanym suite i `tsc --noEmit`
- handoff i review zapisane

## Otwarte pytania
- brak
