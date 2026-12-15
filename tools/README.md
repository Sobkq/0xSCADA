# tools/ — mapa narzędzi

To jest indeks, nie lista do przeczytania. Agent czytaj tylko narzędzia wskazane w briefie.

## Pamięć i stan
| Narzędzie | Po co | Kiedy / kto |
|---|---|---|
| `state.py` | generuje `STATE.md`, `ops/*.json`, log; `--check` wykrywa nieświeże widoki | main, hook pre-commit |
| `event.py` | append-only event log (`work/events/events.jsonl`) | main, narzędzia |
| `activity.py` | tani stan sesji (running/done/hung/exhausted, kroki, kontekst, kompaktacje, fork) | main, orkiestrator |
| `cost.py` | ledger kosztów (`work/costs/costs.jsonl`) i podsumowania | panel, main |
| `rotation.py` | doradca rotacji per model (`--advise`, `--from-activity`, `--set`) | main, panel |
| `violations.py` | przegląd i rozwiązywanie wpisów `violations.log` (archiwum z powodem) | main, po naprawie |
| `library.py` | import md/txt bez zmiany treści, INDEX, check | user, main |
| `merge-task.py` | bramka review przed merge + weryfikacja zamkniętych zadań w zakresie pushu | main |
| `fork.py` | rejestr forków, ciepłe bazy, join, reap, rotacja z transferem dzieci | main, harness |

## Planowanie i zgody
| Narzędzie | Po co | Kiedy / kto |
|---|---|---|
| `approve.py` | jedyny pisarz `approved_*`/`plan_hash`; emituje event approval | main po zgodzie usera |
| `transcript.py` | dosłowny zapis wypowiedzi usera (`T-...`) | main |
| `new-id.py` | kolejne ID artefaktów | planowanie |

## Modele i panel
| Narzędzie | Po co | Kiedy / kto |
|---|---|---|
| `panel.py` | lokalny panel API (127.0.0.1, token, allowlista) | user/main |
| `debug-panel.html` | UI panelu: Wizja + Konfiguracja; offline fallback | user |
| `model-watch.py` | watchdog dostępności/zawieszeń; raport-only | main, panel |
| `set-models.py` | ustawia model roli w `opencode.jsonc` | panel/main |

## Kontrola jakości
| Narzędzie | Po co | Kiedy / kto |
|---|---|---|
| `lint.py` | walidacja artefaktów, budżetów, uprawnień | przed commitem |
| `scope-check.py` | zmiany w scope, overlap zadań | przed delegacją |
| `repo-map.py` | mapa repo (`REPO_MAP.md`) | start pracy |
| `maintenance.py` | raport utrzymania | okresowo |
| `skills-index.py` | generuje `docs/SKILLS.md` | po zmianie skilli |

## Wizja
| Narzędzie | Po co | Kiedy / kto |
|---|---|---|
| `vision.py` | agregat Wizji (brief, intent, taski, handoffy, modele, konflikty) bez LLM | panel `/api/vision`, CLI |

## Setup
| Narzędzie | Po co | Kiedy / kto |
|---|---|---|
| `install-hooks.py` | ustawia `core.hooksPath` na `tools/hooks` | setup |
| `doctor.py` | read-only diagnostyka środowiska i repo (OK/WARN/FAIL, bez sieci) | setup, main, user |
| `push-check.py` | czy jest coś do wypchnięcia; ankieta push teraz / później / bez pusha | main, przed nowym zadaniem |
| `bootstrap.py` | wywiad: modele ról, hooki, pierwszy INTENT/M1; `--dry-run`, bez częściowego zapisu | setup, main |
| `run-main.ps1` | wrapper uruchomienia sesji main | user |

## Zasady
- Nowe narzędzie = wpis tutaj + test + `.cmd` + krótki `--help`.
- Nie przenosić narzędzi do podkatalogów bez audytu ścieżek (hooki, skille, testy, `.cmd`, dokumentacja).
- Preferuj `py -3 tools/<tool>.py --help` zamiast czytania całego źródła.
- Narzędzia, które kosztują tokeny albo zmieniają config: `model-watch` (availability), `panel`/`set-models` (mutacje), `approve` (taski).
