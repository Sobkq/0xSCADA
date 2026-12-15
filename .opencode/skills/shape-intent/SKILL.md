---
name: shape-intent
description: Użyj w trybie PLANOWANIE, gdy user opisuje nową aplikację lub dużą zmianę, albo gdy brak jasnych must-have, non-goals i punktów rozszerzeń. Zamienia intencję w zatwierdzony APPLICATION BRIEF.
---
# shape-intent
Cel: zatwierdzony brief, zanim powstaną taski.

## Krok 1: wywiad
- Zacznij od problemu: objaw, kogo boli, dowód rozwiązania. Bez tego nie ma briefu.
- Pytaj partiami po 5-8, każde pytanie z proponowanym defaultem.
- Nie pytaj o implementację; pytaj o efekty, użytkowników i ograniczenia.
- Zbieraj: problem, scenariusze, must-have, should/could, non-goals, jakość, dane, interfejsy, przyszłe rozszerzenia, ryzyka.
- Każda must-have: cytat usera + akceptacja Given/When/Then + dowód.

## Krok 2: parafraza (brama)
- Zapisz `work/interpretations/INT-NNNN.md` z `templates/interpretation.md`: cel, must-have, non-goals, założenia, pytania, mapowanie M-NN → rozumienie.
- Poproś usera o korektę. Bez akceptacji NIE twórz tasków; po akceptacji ustaw `status: approved` i `approved_by`.

## Krok 3: fitness check
- Dla każdej must-have i punktu X-NN: `supported | needs-spike | conflict`.
- Konflikt: pokaż opcje i poproś o decyzję. Nie zgaduj.

## Krok 4: pre-mortem
- „Za 3 miesiące przebudowaliśmy pół aplikacji. Dlaczego?” Top 5 przyczyn → mitigacje.

## Krok 5: brief
- Brief zaczyna się od problemu (objaw / kogo boli / dowód), dopiero potem cel i must-have.
- `templates/application-brief.md` → `ops/intent/APPLICATION_BRIEF.md`.
- Założenia → `ops/intent/ASSUMPTIONS.yaml`.
- Punkty rozszerzeń: tylko prawdopodobne; nie abstrahuj na zapas.

## Krok 6: zatwierdzenie
- User mówi „zatwierdzam” → `tools/transcript last` → status `approved` + wersja.
- Dopiero potem `plan-work` i taski z `intent_refs`.

## Zasady
- Nie pytaj o oczywiste; zapisz default i pytaj tylko, gdy wpływa na must-have.
- Nie obiecuj architektury, której nie da się dostarczyć małymi krokami.
- Vertical slice przed szeroką budową.
