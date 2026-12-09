# Meridian: Kurztest am Laptop (Phase M12 — Geräte-Abnahme)

Status: **Vorbereitung**. Jeder Punkt unten ist **NOT RUN**, bis du ihn selbst auf dem ThinkPad X1 Yoga getestet und zurückgemeldet hast. Lokale CI und Headless-Tests belegen keine echte Hardware (DRM/GPU, Backlight, Audio, Touchpad, Suspend, externer Monitor).

## Sicherheitsnetz & Rückweg (vorher)

```bash
tar czf ~/cfg-backup-$(date +%Y%m%d).tgz ~/.config
```

- **Zurück zu XP Luna (sofort nach Ab-/Anmelden):**
  ```bash
  ricebowl de recipe-select --recipe xp-luna-columns
  ```
- **Zurück zu XFCE:** Im Login-Bildschirm **Xfce Session** wählen.
- **Paket-Rollback:** Früheres `dist/fresh-*`-Paketset mit `sudo apt-get install --reinstall ./…` wiederherstellen.
- **Zweite Konsole im Notfall:** `Ctrl+Alt+F3`.

## Aktivierung (erst nach Paket-Installation mit deinem OK)

```bash
ricebowl de recipe-select --recipe meridian
```
Danach abmelden und in **RiceBowl (Native Wayland Preview)** neu anmelden.

## M12-Checkliste (nur vom Besitzer auszufüllen)

| Bereich | Prüfpunkt | Ergebnis (`PASS`/`FAIL`/`NOT RUN`) | Notiz |
| --- | --- | --- | --- |
| **Dock** | App per Klick starten, Running-Dot erscheint | NOT RUN | |
| **Dock** | Anheften / aus Dock lösen + Ziehen zum Umsortieren | NOT RUN | |
| **Dock** | Vergrößerung (Magnification) flüssig ohne Hänger | NOT RUN | |
| **Dock** | Auto-Hide ein/aus (Einblenden am Bildschirmrand) | NOT RUN | |
| **Dock** | Squircle-Icons (Meridian) + Papirus-Fallback für sonstige Apps | NOT RUN | |
| **Menüleiste** | RiceBowl-Menü („Über diesen Computer“, Einstellungen, Sofort beenden, Ruhezustand/Neustart/Ausschalten/Sperren/Abmelden) | NOT RUN | |
| **Menüleiste** | Fettgedruckter aktiver App-Name + Menüs App / Datei / Fenster (`Ausblenden`, `Beenden`) | NOT RUN | |
| **Menüleiste** | Status-Karten (WLAN, Bluetooth, Ton, Akku, Tastaturlayout) zeigen echte Werte | NOT RUN | |
| **Menüleiste** | Klick auf Uhr öffnet Mitteilungszentrale inkl. Verlauf & Bitte-nicht-stören | NOT RUN | |
| **Kürzel & Fenster** | `Super+Tab` (App-Umschalter), ``Super+` `` (gleiche App), `Super+Q/W/M/H` | NOT RUN | |
| **Kürzel & Fenster** | `Strg+Hoch` (Mission Control mit Spaces), `Strg+Links/Rechts` (Space wechseln) | NOT RUN | |
| **Kürzel & Fenster** | `Super+Alt+Links/Rechts` (Fensterhälften), `Super+Umschalt+3/4` (Screenshots) | NOT RUN | |
| **Kontrollzentrum** | Echter Display-Helligkeitsregler auf ThinkPad-Backlight | NOT RUN | |
| **Kontrollzentrum** | Echter Lautstärkeregler + Ausgabegeräte-Wechsel (PipeWire/Pulse) | NOT RUN | |
| **Kontrollzentrum** | Fokus/Bitte-nicht-stören, Live-Dunkelmodus, Tastaturbeleuchtung (falls vorhanden), Aktuelle Wiedergabe | NOT RUN | |
| **Spotlight & Launchpad** | `Super+Leertaste` findet Flatpak-Apps, Namen mit Leerzeichen, Rechenausdrücke (`12*(3+4)`), Einstellungen | NOT RUN | |
| **Spotlight & Launchpad** | `F4` / Dock-Symbol öffnet Launchpad, Suche + Seitenwechsel per Tastatur/Mausrad | NOT RUN | |
| **Desktop & Einstellungen** | Rechtsbündige Desktop-Symbole, USB-Stick erscheint & lässt sich auswerfen, Rechtsklick → Neuer Ordner / Informationen | NOT RUN | |
| **Desktop & Einstellungen** | `ricebowl de settings --meridian` (deutsche Beschriftungen, Suche, echte Werte) | NOT RUN | |
| **App-Theming** | GTK3/GTK4-Apps hell/dunkel + Schrift `Inter` + CSD-Buttons links; System-Cursor & `~/.config/gtk-*` unverändert | NOT RUN | *(Bekanntes Limit: Qt5-Innenfläche im Dunkelmodus ohne `qt5ct`/`qt6ct` bleibt hell)* |
| **Sperren & Standby** | `Super+Strg+Q` sperrt mit Meridian-Szene + Avatar (`swaylock`-Ring) und entsperrt sauber | NOT RUN | |
| **Sperren & Standby** | Suspend / Resume (Deckel zu & auf) kehrt stabil zurück | NOT RUN | |
| **HiDPI & Multi-Monitor** | Skalierung `1.6` bei `2560×1440`: Schrift, Menüleiste, Dock und Icons scharf | NOT RUN | |
| **HiDPI & Multi-Monitor** | Externer Monitor: Menüleiste auf beiden, Dock nur auf Primär, Popup auf geklicktem Monitor | NOT RUN | |
| **Rollback** | `ricebowl de recipe-select --recipe xp-luna-columns` → Ab-/Anmelden: XP Luna sieht aus und verhält sich exakt wie vorher | NOT RUN | |

## Bei Problemen

Stopp bei: Sperre umgehbar, Eingabe friert ein, Dateien fehlen, kein Rückweg zu XP Luna/XFCE. Diagnose-Paket erstellen (ändert nichts am System):

```bash
ricebowl de support-bundle --out "$HOME/ricebowl-support-$(date +%Y%m%d-%H%M).json"
```
