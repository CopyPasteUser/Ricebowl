# Meridian gegen macOS Big Sur: Vergleichstabelle

Stand: Ende Sprint 2. Dies ist eine Ist-Aufnahme, keine Änderung. Nichts hieraus wird ohne Freigabe des Owners umgesetzt.

## Quellenlage

Nur wenige Big-Sur-Zahlen sind belegt:

- Menüleiste 24 pt (Big Sur), zuvor 22 pt in Yosemite: <https://bjango.com/articles/designingmenubarextras/>
- Toolbar-Icons 24x24 px statt 19x19 px in Catalina: <https://sketch.com/blog/how-we-redesigned-our-toolbar-icons-for-big-sur-and-monterey>
- Mehr vertikaler Abstand zwischen Menüeinträgen, mehr Polster um die Fensterknöpfe, deutlich rundere Fensterecken: <https://www.macstories.net/stories/macos-big-sur-the-macstories-review/5/>, <https://sixcolors.com/?p=17971>, <https://bugzilla.mozilla.org/show_bug.cgi?id=1670150>
- Dock: Größe und Vergrößerung sind zwei Schieberegler (Apple-Support-Seite zu Schreibtisch- und Dock-Einstellungen).

Alle übrigen Big-Sur-Werte unten sind Erinnerungswerte ohne gefundene Primärquelle und deshalb mit „ca." markiert. Sie sind vor jeder Pixel-Entscheidung gegen echte Captures oder Apples Design-Vorlagen zu prüfen. Die Werte, die Meridian betreffen, stammen aus dem Code.

## Tabelle

Aufwand: S = unter einem halben Tag, M = ein bis zwei Tage, L = mehrere Tage oder eigener Sprint.

| Punkt | Big Sur | Meridian jetzt | Lücke | Aufwand | Vorschlag |
|---|---|---|---|---|---|
| Menüleiste Höhe | 24 pt (belegt) | 24 px (`meridian_menubar::BAR_HEIGHT`) | keine | – | behalten |
| Menüleiste Hintergrund | transluzent, Wallpaper-Tönung (Vibrancy) | halbtransparent, keine Wallpaper-Tönung | echte Vibrancy fehlt | M | Wallpaper-Mittelwert pro Bildschirmzone berechnen und als Tönung nutzen (S10.1), Schalter „Transparenz reduzieren" |
| Menüeintrag Höhe | ca. 22 pt, mit etwas mehr Luft als Catalina | 24 px in Menüleisten-Menüs, Dock- und Desktop-Kontextmenü (Owner-Entscheidung 13.12.) | keine | – | erledigt |
| Menü Eckenradius, Trenner | ca. 6 pt, dünner Trenner | Pill-Radius und Trenner vorhanden, Breite 228 | Feinwerte ungeprüft | S | Pixelvergleich mit Capture (S10.7) |
| Dock Standardgröße | ca. 48 pt Kachel, Vergrößerung aus | 48 px, Vergrößerung standardmäßig aus (Owner-Entscheidung 13.12.), in Einstellungen schaltbar, Faktor 1,6 | keine | – | erledigt |
| Dock Form | schwebende, transluzente Platte, Punkte unter laufenden Apps | schwebende Platte, Laufpunkte, Trenner, Drag-Umordnen, Papierkorb | Hinzufügen per Drag aus Launchpad/RiceField, Ausblende-Animation beim Entfernen, Minimieren-Effekt fehlen | M | S3-Rest bauen |
| Dock Icons | einheitliche Squircle-Kachel mit Verlauf | eigene Icon-Packung, Fremd-Icons bekommen Squircle-Platte (S10.5, nur Meridian-Profil) | Drittanbieter-Icons bleiben unterschiedlich gut | S | Platte reicht, Premium-Redo der eigenen Icons nach Contact-Sheet-Freigabe |
| Fenster Ecken | ca. 10 pt, alle vier Ecken | 10 px, nur obere Ecken (labwc 0.7.1) | untere Ecken, Schatten, Unschärfe, Animationen nicht möglich | L | Bauskript `scripts/build_labwc_072.sh` liegt bereit (private Installation, Owner-Freigabe 13.12.); Schatten-Keys noch nicht geschrieben, Details in `docs/meridian-window-chrome-limits.md` |
| Fenster Knöpfe | rot/gelb/grün, links, Hover-Symbole, mehr Polster | links, Hover-Symbole | Polster und Grün = Vollbild-Verhalten ungeprüft | S | Pixelvergleich, Grün-Verhalten festlegen |
| Fensterwechsel/Animationen | Öffnen, Schließen, Minimieren, Space-Wechsel animiert | keine Fensteranimationen (labwc 0.7.1) | Animations-Engine fehlt | L | S10.3, nur für Shell-eigene Flächen (Menüs, Dock, Panels), nicht für Fenster |
| Control Center | Kacheln für WLAN, Bluetooth, Fokus, Helligkeit, Lautstärke, Now Playing | Panel mit echten Zuständen, Lautstärke, Helligkeit, Night Shift | Optik und Kachelraster nicht deckungsgleich | M | S4-Rest: Raster und Abstände angleichen |
| Benachrichtigungen | Banner oben rechts, gruppiert, Aktionen | mako-basiert, Banner, Aktionen, Zentrale | keine Gruppierung nach App | M | später, mako-Grenzen prüfen |
| Widgets | Seitenleiste in der Mitteilungszentrale | nicht gebaut | fehlt | L | nur auf Wunsch; vorher Vorschlag |
| Spotlight | zentrales Suchfeld, Apps, Dateien, Rechner | vorhanden (Suche, Apps, Dateien) | Ergebnisgruppen und Vorschau schlanker | M | auf Wunsch |
| Launchpad | Vollbild-Raster mit Seiten | vorhanden | Seitenwechsel-Animation fehlt | S | mit S10.3 |
| Screenshot | Shift+Cmd+5 Leiste, Timer, Vorschau-Miniatur unten rechts | Panel Shift+Super+5, Auswahl/Fenster/Voll, Timer, Zwischenablage | eigene Vorschau-Ecke mit Wischen fehlt, nur Benachrichtigungs-Icon | M | eigene Miniatur-Ecke, wenn gewünscht |
| Emoji | Ctrl+Cmd+Space, Suche, Kategorien, Hautton | Super+Space, Suche (englische Unicode-Namen), Kategorien, Hautton | keine ZWJ-Sequenzen und Flaggen, nur englische Suche | M | Datenquelle mit Folgen und deutschen Namen erweitern |
| Teilen | Share-Menü überall, AirDrop | Netzwerk-Karte „Share nearby" über LocalSend, ehrlicher „nicht installiert"-Zustand | Senden/Empfangen nicht verifiziert, Share-Menü im Dateimanager hängt an RiceField | L | S7 im Repo `~/Ricefield` |
| Fingerabdruck | Touch ID | Einstellungs-Seite über fprintd, ehrlich „kein Leser" | kein Leser vorhanden, PAM nur als Opt-in-Skript | S | Hardware-Test durch Owner |
| Boot-Bildschirm | Apfel mit Fortschritt | Plymouth-Theme gebaut, nicht aktiv | nie gerendert, nie aktiviert | S | Aktivierung nur nach Owner-Freigabe |
| Schrift | San Francisco, tabellarische Ziffern | Inter, wenn `fonts-inter` installiert ist (Sitzungspaket empfiehlt es, Owner-Entscheidung 13.12.), sonst Liberation Sans | keine tabellarischen Ziffern (fontdue kennt keine OpenType-Features) | M | Uhr/Zähler mit festen Ziffernbreiten über rustybuzz-Features oder Ziffernzellen |
| Reduce Motion / Transparency | Systemschalter | nicht vorhanden | Barrierefreiheit fehlt | S | Schalter in Einstellungen, von Shell gelesen (zusammen mit S10.1/S10.3) |
| GTK/Qt-Apps | einheitliches Aussehen | Theming-Doku, Teilabdeckung | Qt/GTK4-Feinschliff offen | M | S10.4 |
| Dateimanager | Finder: Spalten, Galerie, Vorschau | eigener Dateimanager mit Drag, Papierkorb, Vorschau teils | Strg-Drag-Kopie, Doppelklick-Öffnen nicht verifiziert | M | S6-Rest |
| Sperrbildschirm | Anmeldefenster mit Benutzer, Touch ID | Sperre nach `docs/meridian-lock.md` | eigener Locker, Fingerabdruck-Abfrage fehlt | L | Owner-Entscheidung zum Locker |
| Cursor | Pfeil, Hand, I-Balken, Wartekreis | eigene Cursor, Hand-Form-Rückmeldung offen | nicht alle Formen geprüft | S | Prüfung auf echter Sitzung |

## Was Linux hier nicht leisten kann

- Echte Fenster-Vibrancy und -Schatten: labwc 0.7.1 kennt sie nicht. Schatten ab 0.7.2.
- Fensteranimationen: labwc besitzt sie nicht. Nur Shell-Flächen lassen sich animieren.
- Einheitliche Fensterdekoration bei Apps mit eigener Titelleiste (GTK4, Electron, Qt-CSD).
- Systemweite Schrift-Ersetzung ohne Eingriff in Nutzerdateien.

## Offene Entscheidungen für den Owner

Am 13.12. entschieden: Dock-Vergrößerung standardmäßig aus, Inter als Schrift, labwc-0.7.2-Bauskript vorbereiten, WLAN-Powersave und Keyring-Start ausführen.

Ebenfalls am 13.12. entschieden: Menüzeilen 24 px, keine Widgets, swaylock als Sperrbildschirm behalten, Icon-Redo nur über ein Contact Sheet zur Freigabe.

Noch offen: nichts außer den hardwareabhängigen Prüfungen aus der Owner-Checkliste und dem Contact Sheet für die Icons.
