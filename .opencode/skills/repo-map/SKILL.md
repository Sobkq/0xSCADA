---
name: repo-map
description: Użyj na początku pracy w nieznanym fragmencie repo i przed szerokim przeszukiwaniem. Czyta mapę repo, sprawdza aktualność, odświeża w razie potrzeby.
---
1. Przeczytaj work/state/REPO_MAP.md. Nagłówek: map_sha.
2. git diff --stat <map_sha>..HEAD. Zmiany w katalogach, modułach, punktach wejścia = nieaktualna.
3. Nieaktualna: uruchom tools/repo-map.
4. Pracuj od mapy do plików. Nie przeszukuj całego repo, gdy mapa wskazuje.
5. Mapa myli się z rzeczywistością: zapisz w handoffie. Nie edytuj mapy ręcznie.
