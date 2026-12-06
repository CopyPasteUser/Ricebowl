# XP Luna: Kurztest am Laptop (P3-1 bis P3-3)

Status: Vorbereitung. Alles hier ist **NOT RUN**, bis du es selbst gesehen hast.
Die Software-Tests (lokale CI) belegen keine Hardware. Die vollständige Matrix und die
Regeln stehen in `docs/xp-luna-first-acceptance.md`, die Installation in
`docs/laptop-trial-plan.md`.

## Sicherheitsnetz vorher (2 Minuten)

```bash
tar czf ~/cfg-backup.tgz ~/.config
```

Zweite Shell: `Ctrl+Alt+F3`. Zurück zu XFCE: im Login-Bildschirm **Xfce Session** wählen.
Nichts davon ändert die Standard-Sitzung.

## Schritt A: Vorschau im Fenster (ohne Installation, 5 Minuten)

Prüft Start-Menü, Taskleiste, Dialoge, Systemsteuerung. Prüft **nicht** Login, Sperren,
Standby, GPU.

```bash
ricebowl-wayland-app de check --json
ricebowl-wayland-app de start --nested --panel native --recipe xp-luna-columns
```

## Schritt B: Installation und Anmeldung (nur nach deinem Ja, 15 Minuten)

Befehle: `docs/laptop-trial-plan.md`, Abschnitt 3. Dann im Login **RiceBowl (Native Wayland
Preview)** wählen.

## P3-1 Login

| Prüfen | Ergebnis (PASS/FAIL/NOT RUN) | Notiz |
|---|---|---|
| Sitzung im SDDM-Auswahlmenü sichtbar | | |
| Erste Anmeldung landet in Luna | | |
| Abmelden und neu anmelden bleibt Luna | | |
| Zurück zu XFCE funktioniert | | |

## P3-2 HiDPI (2560×1440)

| Prüfen | Ergebnis | Notiz |
|---|---|---|
| Skalierung einstellen (z. B. 1,5), Taskleiste, Start-Menü, Icons scharf | | |
| Titelleisten und Text in einer GTK-App lesbar | | |
| Externer Monitor mit anderer Skalierung | | |

## P3-3 Eingabe

| Prüfen | Ergebnis | Notiz |
|---|---|---|
| Deutsches Layout inkl. AltGr (€, @, \|) | | |
| TrackPoint, Mittelklick-Scrollen, Touchpad | | |
| Touchscreen-Tipp und langer Druck, falls vorhanden | | |
| Stift, falls vorhanden | | |

## Wenn etwas schiefgeht

Stopp bei: Sperre lässt sich umgehen, Eingabe friert ein, Dateien weg, kein Weg zurück
zu XFCE. Dann zurück zu XFCE und eine Datei für den Fehlerbericht erzeugen (verändert
nichts):

```bash
ricebowl-wayland-app de support-bundle --out "$HOME/ricebowl-support-$(date +%Y%m%d-%H%M).json"
```

Datei vor dem Weitergeben lesen, die Schwärzung ist nur bestmöglich.
