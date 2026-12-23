# Mitmachen bei Haushaltsdaten

Fehlermeldungen, Testdateien und Verbesserungen sind willkommen.

## Fehler melden

Schreib dazu, was du getan hast, was du erwartet hast und was passiert ist, dazu Betriebssystem und Version.
Haushaltspläne nicht hochladen, sondern die Adresse der amtlichen Quelle und deren Lizenz nennen.

## Code beitragen

1. Repository klonen und eine Umgebung anlegen: `python -m venv .venv`
2. Umgebung aktivieren, unter Windows `.venv\Scripts\activate`, sonst `source .venv/bin/activate`
3. Installieren: `python -m pip install -e ".[test]"`
4. Testen: `python -m pytest`

Tests, die große Testdaten oder andere Programme brauchen, werden ohne diese übersprungen.

Zu jeder Änderung gehört ein Test, der ohne sie fehlschlägt. Ein Betrag gilt nur dann als geprüft, wenn eine Rechenregel ihn bestätigt. Alles andere bleibt „ungeprüft“ oder wird als Lesefehler gemeldet. Städtenamen gehören ins Profil, nicht in den Code.

Beiträge stehen wie das Projekt unter der GPL-3.0 oder einer späteren Version.
