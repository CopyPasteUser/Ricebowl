"""The ONE Control Panel (RiceSpice) UI catalog for German (WP P1-1).

English source strings are the message ids (gettext-style). German is used
when LC_ALL > LC_MESSAGES > LANGUAGE > LANG selects ``de``; every other
locale falls back to English. No system locale is changed and no gettext
daemon or compiled .mo file is needed.

Wording follows the XP-era German Control Panel (roadmap decision O-3):
"Systemsteuerung", "Darstellung und Designs", "Eigene Dateien",
"Arbeitsplatz", "Ausschalten", "Abmelden", "Drucker und Faxgeräte".

``translate`` resolves, in order: an exact msgid, an f-string template such
as ``"Connect to {}"`` (holes are filled with the original values, each
translated if it is itself a msgid), and a prefix such as ``"Battery: "``
followed by a value. Anything else (an SSID, a device or printer name) is
returned unchanged, so user data is never rewritten.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping

_SAME = frozenset({
    "Controller", "Touchpad", "Touchscreen", "Firewall", "Firmware", "Riceware", "SteamOS",
    "Apps", "Magenta", "Gold", "Widgets", "Software",
    "Downloads",
    "Bluetooth", "Finder", "Internet", "Terminal", "Status", "OK", "Monospace", "Sans", "Serif",
    "RiceSpice", "Gtk", "Gdk", "Chrome", "Classic", "Campus-WiFi", "Gateway", "Standardprogramme",
    "Input", "Audio", "Display", "Desktop", "Position", "Name", "Orange", "Night Shift", "Mission Control", "Launchpad", "Balance", "Internet & System", "Updates", "E-Mail", "Sound", "Pause", "IBus",
    "Ethernet", "VPN", "WireGuard", "Hardware", "Dock", "System", "Trackpad", "Kernel", "Linux",
    "Launchpad", "Mission Control", "Windows 10",
    # Product and rice names, and a widget kind spelled the same in German.
    "Luna", "Cobalt", "Phantom", "Anton", "RiceCooker", "Text",
    "Flatpak", "Pacman", "Zypper", "PackageKit",
    "Meridian (macOS)", "Cobalt (Windows 10)", "Luna (Windows XP)", "Phantom (Noir-Comic)",
    # Cities, units & identical labels used by Clock / Screenshot / Color Picker / Font Viewer.
    "Timer", "Local", "London", "New York", "Tokyo", "Start", "Stop",
})

GERMAN: dict[str, str] = {
    # The Input page and its tabs.
    "Key repeat and layout":
        "Tastenwiederholung und Layout",
    "Pointer speed and scrolling":
        "Zeigergeschwindigkeit und Scrollen",
    "Speed, tapping and gestures":
        "Geschwindigkeit, Tippen und Gesten",
    "Game controller as mouse and keyboard":
        "Gamecontroller als Maus und Tastatur",
    "Screen rotation and on-screen keyboard":
        "Bildschirmdrehung und Bildschirmtastatur",
    "Shortcuts of this rice and your own":
        "Kürzel dieses Rice und eigene",
    "Slow":
        "Langsam",
    "Fast":
        "Schnell",
    "Long":
        "Lang",
    "Short":
        "Kurz",
    "Related settings":
        "Verwandte Einstellungen",
    "Mouse":
        "Maus",
    "Touchpad":
        "Touchpad",
    "Touchscreen":
        "Touchscreen",
    "Keyboard, mouse, touchpad, controller and shortcuts":
        "Tastatur, Maus, Touchpad, Controller und Tastenkombinationen",
    "Keyboard, mouse, touchpad and controller":
        "Tastatur, Maus, Touchpad und Controller",
    "Set up the keyboard, mouse, touchpad and game controller":
        "Tastatur, Maus, Touchpad und Gamecontroller einrichten",
    "Input and Other Hardware":
        "Eingabe und andere Hardware",
    "Keyboard, mouse, controller and printers":
        "Tastatur, Maus, Controller und Drucker",
    "Keyboard, mouse, controller":
        "Tastatur, Maus, Controller",
    "Bluetooth and printers":
        "Bluetooth und Drucker",
    "Input Properties":
        "Eigenschaften von Eingabe",
    "Change the keyboard layout…":
        "Tastaturlayout ändern…",
    "Natural scrolling (mouse and touchpad)":
        "Natürliches Scrollen (Maus und Touchpad)",
    "Restoring the inherited settings covers keyboard, mouse and touchpad together.":
        "Das Wiederherstellen der übernommenen Einstellungen gilt für Tastatur, Maus und Touchpad zusammen.",
    # Phantom settings pages.
    "Theme, desktop icons and terminal style": "Design, Desktopsymbole und Terminalstil",
    "Desktop background and daily image": "Desktophintergrund und Bild des Tages",
    "Show, hide and reset desktop widgets": "Desktop-Widgets anzeigen, ausblenden und zurücksetzen",
    "Taskbar & panel": "Taskleiste & Panel",
    "Bar layout, clock format and launcher options": "Leistenaufbau, Uhrzeitformat und Startmenü-Optionen",
    "Lock screen timeout and wallpaper": "Sperrzeit und Hintergrund des Sperrbildschirms",
    "Focus & DND": "Fokus & Nicht stören",
    "Silence interruptions and alert rules": "Unterbrechungen stummschalten und Hinweisregeln",
    "Audio devices, effects and media playback": "Audiogeräte, Effekte und Medienwiedergabe",
    "Biometric unlock sensor enrollment": "Fingerabdruck zum Entsperren einrichten",
    "Current user, avatar and password": "Aktueller Benutzer, Profilbild und Kennwort",
    "About system": "Systeminformationen",
    "Device, kernel and RiceBowl version": "Gerät, Kernel und RiceBowl-Version",
    "Topbar & taskbar": "Topleiste & Taskleiste",
    "The taskbar lists your running windows. Right-click one for its window actions.": "Die Taskleiste zeigt Ihre laufenden Fenster. Ein Rechtsklick öffnet die Fensteraktionen.",
    "Clock format": "Uhrzeitformat",
    "Choose the time format shown in the Phantom topbar clock.": "Wählen Sie das Zeitformat der Uhr in der Phantom-Topleiste.",
    "Quick links": "Schnellzugriff",
    "Desktop widgets…": "Desktop-Widgets…",
    "Wallpaper…": "Hintergrundbild…",
    "Keyboard shortcuts…": "Tastenkürzel…",
    "Files": "Dateien",
    "Computer": "Arbeitsplatz",
    "Browser": "Webbrowser",
    "Choose either Luna, Meridian, Windows 10, or Phantom settings view": "Wählen Sie entweder die Luna-, Meridian-, Windows-10- oder Phantom-Ansicht der Einstellungen",
    "Invalid desktop icon action": "Ungültige Aktion für Desktopsymbol",
    # P2-6 XP Control Panel: task pane, property sheets, plain-language subtitles.
    "See Also": "Siehe auch",
    "‹  Back to categories": "‹  Zurück zu den Kategorien",
    "Power Options": "Energieoptionen",
    "or pick a Control Panel icon": "oder wählen Sie ein Systemsteuerungssymbol",
    "Display Properties": "Eigenschaften von Anzeige",
    "Sounds and Audio Devices Properties": "Eigenschaften von Sounds und Audiogeräte",
    "Power Options Properties": "Eigenschaften von Energieoptionen",
    "Settings": "Einstellungen",
    "Dark mode": "Dunkelmodus",
    "Find a setting": "Einstellung suchen",
    "GPU mode enables smooth animations, Nvidia & Steam/Wine. Low-RAM saves ~40-60 MB RAM. Applies on next login.":
        "Der GPU-Modus bietet flüssige Animationen, Nvidia und Steam/Wine. Der RAM-Sparmodus spart etwa "
        "40-60 MB. Gilt ab der nächsten Anmeldung.",
    "Could not save the setting: {}": "Einstellung konnte nicht gespeichert werden: {}",
    "Displays, scaling, night light and arrangement":
        "Bildschirme, Skalierung, Nachtlicht und Anordnung",
    "Output, input and volume":
        "Ausgabe, Eingabe und Lautstärke",
    "Notifications & actions":
        "Benachrichtigungen und Aktionen",
    "Notification service and inbox":
        "Benachrichtigungsdienst und Posteingang",
    "Focus assist":
        "Benachrichtigungsassistent",
    "Silence notification banners":
        "Benachrichtigungsbanner stummschalten",
    "Power & sleep":
        "Netzbetrieb und Energiesparen",
    "Battery, screen and sleep timers":
        "Akku, Bildschirm- und Ruhezeiten",
    "About":
        "Info",
    "Device and system information":
        "Geräte- und Systeminformationen",
    "Bluetooth & other devices":
        "Bluetooth und andere Geräte",
    "Printers & scanners":
        "Drucker und Scanner",
    "Print queues and default printer":
        "Druckerwarteschlangen und Standarddrucker",
    "NetworkManager connections and VPN":
        "NetworkManager-Verbindungen und VPN",
    "Background":
        "Hintergrund",
    "Desktop picture and desktop icons":
        "Desktopbild und Desktopsymbole",
    "Colors":
        "Farben",
    "Dark mode and accent color":
        "Dunkelmodus und Akzentfarbe",
    "Lockscreen":
        "Sperrbildschirm",
    "Lock now and screen timeouts":
        "Jetzt sperren und Bildschirmzeiten",
    "Choose the desktop rice":
        "Desktop-Rice wählen",
    "Search box and window labels":
        "Suchfeld und Fenstertitel",
    "Default apps":
        "Standard-Apps",
    "Your info":
        "Ihre Infos",
    "Picture, account and startup programs":
        "Bild, Konto und Autostart-Programme",
    "Sign-in options":
        "Anmeldeoptionen",
    "Clock and time zone":
        "Uhr und Zeitzone",
    "Ease of Access":
        "Erleichterte Bedienung",
    "System updates":
        "Systemupdates",
    "Display, sound, notifications, power":
        "Anzeige, Sound, Benachrichtigungen, Stromversorgung",
    "Network & Internet":
        "Netzwerk und Internet",
    "Wi-Fi, VPN":
        "WLAN, VPN",
    "Personalization":
        "Personalisierung",
    "Background, lock screen, colors":
        "Hintergrund, Sperrbildschirm, Farben",
    "Accounts":
        "Konten",
    "Change Icon": "Symbol ändern",
    "RiceCooker is unavailable: ": "RiceCooker ist nicht verfügbar: ",
    "Updates come from this computer's apt software sources through PackageKit. Installing asks for the administrator password.":
        "Updates kommen über PackageKit aus den apt-Softwarequellen dieses Computers. Beim Installieren wird das Administratorpasswort abgefragt.",
    "Updates come from this computer's package manager. Installing asks for the administrator password.":
        "Updates kommen vom Paketmanager dieses Computers. Beim Installieren wird das Administratorpasswort abgefragt.",
    "Update sources: {}": "Updatequellen: {}",
    "No supported package manager (apt, pacman, dnf, zypper, apk, xbps) was found on this system.":
        "Auf diesem System wurde kein unterstützter Paketmanager (apt, pacman, dnf, zypper, apk, xbps) gefunden.",
    "zypper is missing.": "zypper fehlt.",
    "apk is missing.": "apk fehlt.",
    "xbps-install is missing.": "xbps-install fehlt.",
    "xbps-query is missing.": "xbps-query fehlt.",
    "xbps-remove is missing.": "xbps-remove fehlt.",
    "Install software": "Software installieren",
    "Search packages (e.g. htop, gimp)…": "Pakete suchen (z. B. htop, gimp)…",
    "Search software": "Software suchen",
    "Search": "Suchen",
    "Searching…": "Suche läuft…",
    "{} result(s)": "{} Ergebnis(se)",
    "No matching packages found.": "Keine passenden Pakete gefunden.",
    "Search failed: {}": "Suche fehlgeschlagen: {}",
    "Installed {} ({})": "{} installiert ({})",
    "You're up to date": "Sie sind auf dem neuesten Stand",
    "Download and install": "Herunterladen und installieren",
    "Update Now": "Jetzt aktualisieren",
    "Checking for updates…": "Es wird nach Updates gesucht…",
    "Restart required": "Neustart erforderlich",
    "Pending patches": "Ausstehende Patches",
    "Available updates": "Verfügbare Updates",
    "Automatic (recommended)": "Automatisch (empfohlen)",
    "Check weekly and notify me": "Wöchentlich prüfen und benachrichtigen",
    "Check daily without notifying": "Täglich prüfen ohne Benachrichtigung",
    "Turn off Automatic Updates": "Automatische Updates deaktivieren",
    "No updates installed yet.": "Es wurden noch keine Updates installiert.",
    "RiceCooker is unavailable: ": "RiceCooker ist nicht verfügbar: ",
    "checkupdates is missing (install the pacman-contrib package). RiceCooker never runs 'pacman -Sy' to check, because a partial upgrade can break Arch Linux.":
        "checkupdates fehlt (Paket pacman-contrib installieren). RiceCooker führt zum Prüfen nie 'pacman -Sy' aus, weil ein Teil-Upgrade Arch Linux beschädigen kann.",
    "pacman is missing.": "pacman fehlt.",
    "dnf is missing.": "dnf fehlt.",
    "rpm is missing.": "rpm fehlt.",
    "dpkg is missing.": "dpkg fehlt.",
    "apt-get is missing.": "apt-get fehlt.",
    "Flatpak is not installed.": "Flatpak ist nicht installiert.",
    "atomupd-manager (the SteamOS updater) is missing.": "atomupd-manager (der SteamOS-Updater) fehlt.",
    "pkexec (polkit) is missing, so administrator rights cannot be requested.":
        "pkexec (polkit) fehlt, daher können keine Administratorrechte angefordert werden.",
    "Last checked: {}": "Zuletzt geprüft: {}",
    "Not checked yet": "Noch nicht geprüft",
    "Working…": "In Arbeit …",
    "Working… {}%": "In Arbeit … {} %",
    "Check failed: {}": "Prüfung fehlgeschlagen: {}",
    "{} update(s) ready to install": "{} Update(s) bereit zur Installation",
    "1 update available": "1 Update verfügbar",
    "{} updates available": "{} Updates verfügbar",
    "1 security update available": "1 Sicherheitsupdate verfügbar",
    "{} updates available ({} security)": "{} Updates verfügbar ({} Sicherheit)",
    "Your software is up to date": "Ihre Software ist auf dem neuesten Stand",
    "Security": "Sicherheit",
    "Check for updates": "Nach Updates suchen",
    "Install all updates": "Alle Updates installieren",
    "Installation failed: {}": "Installation fehlgeschlagen: {}",
    "{} updates installed.": "{} Updates installiert.",
    "Restart the computer to finish.": "Starten Sie den Computer neu, um den Vorgang abzuschließen.",
    "Automatic checks": "Automatische Prüfung",
    "Check for updates automatically": "Automatisch nach Updates suchen",
    "Daily": "Täglich",
    "Weekly": "Wöchentlich",
    "Update preference saved": "Update-Einstellung gespeichert",
    "Check automatically": "Automatisch prüfen",
    "Notify me when updates are ready": "Benachrichtigen, wenn Updates bereitstehen",
    "Flatpak and other package managers are planned; today RiceCooker handles apt packages only.":
        "Flatpak und weitere Paketverwaltungen sind geplant; derzeit verwaltet RiceCooker nur apt-Pakete.",
    "{} updates are ready to install.": "{} Updates sind bereit zur Installation.",
    "{} of them fix security problems.": "{} davon beheben Sicherheitsprobleme.",
    "Updates available": "Updates verfügbar",
    "Uninstall": "Deinstallieren",
    "Uninstall {name}?": "{name} deinstallieren?",
    "{name} cannot be uninstalled": "{name} kann nicht deinstalliert werden",
    "{name} was uninstalled": "{name} wurde deinstalliert",
    "Uninstall failed": "Deinstallation fehlgeschlagen",
    "Uninstalling…": "Wird deinstalliert …",
    "Waiting for authorisation…": "Warte auf Berechtigung …",
    "Package: {package}": "Paket: {package}",
    "Disk space freed: {size}": "Freigegebener Speicher: {size}",
    "These packages will be removed too:": "Diese Pakete werden ebenfalls entfernt:",
    "You will be asked for your password.": "Sie werden nach Ihrem Passwort gefragt.",
    "This launcher is not part of an installed package. Only its menu entry ({path}) will be deleted.": "Dieser Starter gehört zu keinem installierten Paket. Nur sein Menüeintrag ({path}) wird gelöscht.",
    "This is not an application launcher file.": "Das ist keine Starter-Datei einer Anwendung.",
    "The package database could not be read.": "Die Paketdatenbank konnte nicht gelesen werden.",
    "The removal could not be checked.": "Das Entfernen konnte nicht geprüft werden.",
    "The package is not installed.": "Das Paket ist nicht installiert.",
    "No installed package owns this launcher, so there is nothing to uninstall (Snap and AppImage applications are not handled yet).": "Kein installiertes Paket besitzt diesen Starter, daher gibt es nichts zu deinstallieren (Snap- und AppImage-Anwendungen werden noch nicht unterstützt).",
    "{package} is part of the system or of RiceBowl and cannot be uninstalled here.": "{package} gehört zum System oder zu RiceBowl und kann hier nicht deinstalliert werden.",
    "Removing it would also remove system packages: {list}.": "Dabei würden auch Systempakete entfernt: {list}.",
    "The Riceware release pages could not be reached.":
        "Die Riceware-Release-Seiten waren nicht erreichbar.",
    "A Riceware release is incomplete or damaged; nothing was installed.":
        "Eine Riceware-Version ist unvollständig oder beschädigt; es wurde nichts installiert.",
    "The Riceware update failed; the previous version was restored.":
        "Das Riceware-Update ist fehlgeschlagen; die vorherige Version wurde wiederhergestellt.",
    "The Riceware update failed.":
        "Das Riceware-Update ist fehlgeschlagen.",
    "No earlier Riceware version is stored for going back.":
        "Es ist keine frühere Riceware-Version zum Zurückgehen gespeichert.",
    "Sign out and back in to use the new RiceBowl":
        "Melde dich ab und wieder an, um das neue RiceBowl zu nutzen",
    "Authorisation was refused or cancelled": "Die Berechtigung wurde verweigert oder abgebrochen",
    "Another package manager is running; try again when it has finished": "Eine andere Paketverwaltung läuft; versuchen Sie es erneut, wenn sie fertig ist",
    "The package servers could not be reached": "Die Paketserver sind nicht erreichbar",
    "Icon theme": "Symbolthema",
    "Software Update": "Softwareupdate",
    "Update history": "Update-Verlauf",
    "No updates installed yet.": "Noch keine Updates installiert.",
    "Annotate": "Bearbeiten",
    "Crop": "Zuschneiden",
    "Arrow": "Pfeil",
    "Blur": "Verwischen",
    "Undo": "Rückgängig",
    "Check for and install software updates": "Softwareupdates suchen und installieren",
    "Icons": "Symbole",
    "Rice default": "Standard des Rice",
    "Icon theme saved": "Symbolthema gespeichert",
    "Desktop widgets": "Desktop-Widgets",
    "Use rice terminal style": "Terminal im Rice-Stil",
    "Terminal style saved": "Terminal-Stil gespeichert",
    "Use rice browser style": "Rice-Browser-Stil verwenden",
    "Styles Firefox and Waterfox to match this rice. Restart the browser after changing.": "Passt Firefox und Waterfox an dieses Rice an. Nach einer Änderung den Browser neu starten.",
    "Browser style updated (restart browser to apply)": "Browser-Stil aktualisiert (Browser zum Übernehmen neu starten)",
    "Browser style restored": "Browser-Stil wiederhergestellt",
    "No Firefox or Waterfox profile found": "Kein Firefox- oder Waterfox-Profil gefunden",
    # Clock, Color Picker, Font Viewer, RiceShot Annotator.
    "Add a local note for the selected day…": "Lokale Notiz für den gewählten Tag hinzufügen…",
    "Date must be YYYY-MM-DD": "Datum muss im Format JJJJ-MM-TT sein",
    "Imported events ({}): ": "Importierte Termine ({}): ",
    "Lap": "Runde",
    "RiceBowl Clock": "RiceBowl-Uhr",
    "Save note": "Notiz speichern",
    "Saved note for {}": "Notiz gespeichert für {}",
    "Stopwatch": "Stoppuhr",
    "Timer finished": "Timer abgelaufen",
    "Your countdown has reached 00:00.": "Ihr Countdown hat 00:00 erreicht.",
    "Color pick cancelled.": "Farbauswahl abgebrochen.",
    "Copied: {}": "Kopiert: {}",
    "Copy": "Kopieren",
    "Expected P6 PPM output from grim": "P6-PPM-Ausgabe von grim erwartet",
    "Invalid screen coordinate returned by slurp.": "Ungültige Bildschirmkoordinate von slurp.",
    "Pick from Screen": "Vom Bildschirm wählen",
    "Color Picker": "Farbwähler",
    "Sample screen colors & copy HEX, RGB, or HSL": "Bildschirmfarben aufnehmen und HEX, RGB oder HSL kopieren",
    "Low": "Niedrig",
    "Best: {}": "Am besten: {}",
    "World time, countdown timer, stopwatch & calendar notes": "Weltzeit, Timer, Stoppuhr & Kalendernotizen",
    "WORLD CLOCKS": "WELTUHREN",
    "RECENT COLORS": "ZULETZT GENUTZTE FARBEN",
    "DESKTOP RICE": "DESKTOP-RICE",
    "Font Viewer": "Schriftbetrachter",
    "Browse installed families and preview typography live": "Installierte Schriftfamilien durchsuchen und live testen",
    "Rounded translucent dock & bar": "Abgerundetes, durchsichtiges Dock & Leiste",
    "Sharp flat tiles & Start menu": "Scharfe, flache Kacheln & Startmenü",
    "Classic glossy blue & warm cream": "Klassisches Glanzblau & warmes Creme",
    "High-contrast Noir-Comic style": "Kontrastreicher Noir-Comic-Stil",
    "No saved colors yet — click Pick from Screen.": "Noch keine gespeicherten Farben — klicke auf Vom Bildschirm wählen.",
    "Screenshot saved": "Bildschirmfoto gespeichert",
    "5s": "5 s",
    "10s": "10 s",
    "AaBbCc 0123 — Quick fox": "AaBbCc 0123 — Schneller Fuchs",
    "Picked and copied {}": "Ausgewählt und kopiert: {}",
    "Recent colors": "Zuletzt verwendete Farben",
    "RiceBowl Color Picker": "RiceBowl-Farbwähler",
    "Screen color picking requires both slurp and grim.": "Für die Farbpipette werden slurp und grim benötigt.",
    "Truncated PPM pixel payload": "Abgeschnittene PPM-Pixeldaten",
    "Copy family name": "Schriftfamiliennamen kopieren",
    "RiceBowl Font Viewer": "RiceBowl-Schriftbetrachter",
    "Search fonts…": "Schriften suchen…",
    "Select a font family": "Schriftfamilie auswählen",
    "Size:": "Größe:",
    "Style:": "Stil:",
    "The quick brown fox jumps over the lazy dog. 0123456789 ÄÖÜäöüß":
        "Zwölf Boxkämpfer jagen Viktor quer über den großen Sylter Deich. 0123456789 ÄÖÜäöüß",
    "Arrow length must be at least 2 pixels": "Pfeillänge muss mindestens 2 Pixel betragen",
    "Black": "Schwarz",
    "Color": "Farbe",
    "Color:": "Farbe:",
    "Copied to clipboard": "In die Zwischenablage kopiert",
    "Highlight": "Hervorheben",
    "Rectangle": "Rechteck",
    "Redo": "Wiederholen",
    "Save": "Speichern",
    "Saved: {}": "Gespeichert: {}",
    "Selection must be at least 4x4 pixels": "Auswahl muss mindestens 4×4 Pixel groß sein",
    "Stroke width": "Strichstärke",
    "Text annotation cannot be empty": "Textanmerkung darf nicht leer sein",
    "White": "Weiß",
    "Width:": "Breite:",
    # RiceClip UI.
    "RiceClip · Clipboard history": "RiceClip · Zwischenablageverlauf",
    "Session-only text history · search visible previews": "Sitzungsweiser Textverlauf · sichtbare Vorschauen durchsuchen",
    "Filter clipboard previews": "Zwischenablage-Vorschauen filtern",
    "Search RiceClip history previews": "RiceClip-Verlaufsvorschauen durchsuchen",
    "Index": "Nr.",
    "Text preview": "Textvorschau",
    "Length": "Länge",
    "Copy selected": "Auswahl kopieren",
    "Restore selected history item to clipboard": "Ausgewählten Verlaufseintrag in die Zwischenablage kopieren",
    "Pin selected": "Auswahl anheften",
    "Unpin selected": "Anheften lösen",
    "Pin selected clipboard item": "Ausgewählten Eintrag anheften",
    "Pause recording": "Aufzeichnung pausieren",
    "Clear history": "Verlauf leeren",
    "Connecting to existing RiceClip watcher…": "Verbinde mit laufendem RiceClip-Dienst…",
    "RiceClip status": "RiceClip-Status",
    "RiceClip request failed; use Refresh to retry": "RiceClip-Anfrage fehlgeschlagen; mit Aktualisieren erneut versuchen",
    "Paused · Clipboard previews hidden until recording resumes": "Pausiert · Vorschauen ausgeblendet, bis die Aufzeichnung fortgesetzt wird",
    "{} · No clipboard text saved in this session": "{} · Kein Text in dieser Sitzung gespeichert",
    "No previews match your search · {} stored in session memory": "Keine Treffer für die Suche · {} im Sitzungsspeicher",
    "{} · {} {} in volatile session memory · {} pinned": "{} · {} {} im flüchtigen Sitzungsspeicher · {} angeheftet",
    "Paused": "Pausiert",
    "Recording": "Aktiv",
    "item": "Eintrag",
    "items": "Einträge",
    # Welcome wizard.
    "Welcome to RiceBowl": "Willkommen bei RiceBowl",
    "Choose your language, desktop rice, and default app skins.": "Wählen Sie Sprache, Desktop-Rice und Standard-App-Designs.",
    "Skip": "Überspringen",
    "Apply and finish": "Übernehmen und abschließen",
    "Language": "Sprache",
    "Unsupported rice: {}": "Nicht unterstütztes Rice: {}",
    "Unsupported language: {}": "Nicht unterstützte Sprache: {}",
    "Meridian (macOS)": "Meridian (macOS)",
    "Cobalt (Windows 10)": "Cobalt (Windows 10)",
    "Luna (Windows XP)": "Luna (Windows XP)",
    "Phantom (Noir-Comic)": "Phantom (Noir-Comic)",
    "Colors, font and prompt of new terminals follow this rice. Your own shell files stay unchanged.": "Farben, Schrift und Eingabeaufforderung neuer Terminals folgen diesem Rice. Ihre eigenen Shell-Dateien bleiben unverändert.",
    "Show desktop widgets": "Desktop-Widgets anzeigen",
    "Reset widget positions": "Widget-Positionen zurücksetzen",
    "Analog clock": "Analoguhr",
    "Digital clock": "Digitaluhr",
    "System vitals": "Systemwerte",
    "Storage": "Speicher",
    "Network speed": "Netzwerkgeschwindigkeit",
    "Sticky note": "Notizzettel",
    "Focus timer": "Fokus-Timer",
    "Note title": "Notiztitel",
    "Save note": "Notiz speichern",
    "Sticky note saved": "Notizzettel gespeichert",
    "Weather": "Wetter",
    "Date": "Datum",
    "City": "Ort",
    "Weather place": "Wetterort",
    "not set": "nicht festgelegt",
    "Use this place": "Diesen Ort verwenden",
    "Pick a place and press Use this place": "Wähle einen Ort und drücke „Diesen Ort verwenden“",
    "No places found (or search unavailable offline)": "Keine Orte gefunden (oder Suche offline nicht verfügbar)",
    "Weather place saved": "Wetterort gespeichert",
    "Searching sends the city name to Open-Meteo.": "Die Suche sendet den Ortsnamen an Open-Meteo.",
    "Drag a widget on the desktop to move it.": "Ziehe ein Widget auf dem Desktop, um es zu verschieben.",
    "Desktop widgets saved": "Desktop-Widgets gespeichert",
    "Widget positions reset": "Widget-Positionen zurückgesetzt",
    "Used by the menus, the taskbar or Dock and app shortcuts of this rice.":
        "Gilt für Menüs, Taskleiste bzw. Dock und App-Verknüpfungen dieses Rice.",
    "Used by the menus, the taskbar and app shortcuts of this rice.":
        "Gilt für Menüs, Taskleiste und App-Verknüpfungen dieses Rice.",
    "Choose a picture": "Bild auswählen",
    "Pictures (PNG, SVG)": "Bilder (PNG, SVG)",
    "Choose Picture…": "Bild auswählen …",
    "Restore Default": "Standard wiederherstellen",
    "The rice's own icon is used.": "Es wird das Symbol des Rice verwendet.",
    "The picture cannot be read.": "Das Bild kann nicht gelesen werden.",
    "Choose a PNG or SVG picture": "Wählen Sie ein PNG- oder SVG-Bild",
    "The picture does not exist": "Das Bild existiert nicht",
    "Fingerprint Options…":
        "Fingerabdruck-Optionen …",
    "Only if your computer has a supported fingerprint reader.":
        "Nur wenn Ihr Computer einen unterstützten Fingerabdruckleser hat.",
    "Your info, sign-in options":
        "Ihre Infos, Anmeldeoptionen",
    "Time & Language":
        "Zeit und Sprache",
    "Date, region, keyboard layout":
        "Datum, Region, Tastaturlayout",
    "Update & Security":
        "Update und Sicherheit",
    "Teal":
        "Petrol",
    "Mint":
        "Minze",
    "Rust":
        "Rost",
    "Rose":
        "Rosenrot",
    "Violet":
        "Veilchen",
    "Navy":
        "Marineblau",
    "Moss":
        "Moos",
    "Steel":
        "Stahl",
    "Gray":
        "Grau",
    "No matching settings.":
        "Keine passende Einstellung gefunden.",
    "Choose your color":
        "Farbe auswählen",
    "Custom color":
        "Benutzerdefinierte Farbe",
    "selected":
        "ausgewählt",
    "Run a program or open a path": "Programm ausführen oder Pfad öffnen",
    "Desktop icon settings": "Desktopsymboleinstellungen",
    "Desktop icons": "Desktopsymbole",
    "Desktop design": "Desktop-Design",
    "In use": "Aktiv",
    "Next login": "Nächste Anmeldung",
    "A click switches the whole desktop at once and keeps the choice for the next login. Open programs stay open.":
        "Ein Klick wechselt sofort den ganzen Desktop und gilt auch nach der nächsten Anmeldung. Offene Programme bleiben offen.",
    "No RiceBowl session is running here. The choice is used at the next login.":
        "Hier läuft keine RiceBowl-Sitzung. Die Auswahl gilt ab der nächsten Anmeldung.",
    "Shortcuts and files on the desktop": "Verknüpfungen und Dateien auf dem Desktop",
    "Show desktop icons": "Desktopsymbole anzeigen",
    "User's Files": "Dateien des Benutzers",
    "This PC": "Dieser PC",
    "When off, shortcuts and files on the desktop are hidden.":
        "Wenn ausgeschaltet, sind Verknüpfungen und Dateien auf dem Desktop ausgeblendet.",
    "Show the search box":
        "Suchfeld anzeigen",
    "When off, the taskbar shows a search icon.":
        "Wenn ausgeschaltet, zeigt die Taskleiste ein Suchsymbol.",
    "Show labels on taskbar buttons":
        "Beschriftungen auf Taskleistenschaltflächen anzeigen",
    "When off, open windows are shown as icons only.":
        "Wenn ausgeschaltet, erscheinen offene Fenster nur als Symbol.",
    "Right-click a taskbar button to pin an app to the taskbar or unpin it.":
        "Mit einem Rechtsklick auf eine Taskleistenschaltfläche lässt sich eine App anheften oder lösen.",
    "Show accent color on the following surfaces":
        "Akzentfarbe auf den folgenden Oberflächen anzeigen",
    "Title bars and window borders":
        "Titelleisten und Fensterrahmen",
    "Applies at once to the taskbar, Start, flyouts and this window.":
        "Gilt sofort für Taskleiste, Startmenü, Flyouts und dieses Fenster.",
    "Open quick settings":
        "Schnelleinstellungen öffnen",
    "Open the terminal":
        "Terminal öffnen",
    "Shortcuts of this rice":
        "Tastenkürzel dieses Rice",
    "These shortcuts belong to the rice and cannot be changed here.":
        "Diese Kürzel gehören zum Rice und lassen sich hier nicht ändern.",
    "Open Start":
        "Startmenü öffnen",
    "Search apps and files":
        "Apps und Dateien suchen",
    "Open the file manager":
        "Dateimanager öffnen",
    "Open Settings":
        "Einstellungen öffnen",
    "Open the Action Center":
        "Info-Center öffnen",
    "Lock the screen":
        "Bildschirm sperren",
    "Show the desktop":
        "Desktop anzeigen",
    "Open Task View":
        "Aktive Anwendungen öffnen",
    "Switch windows":
        "Fenster wechseln",
    "Switch windows backwards":
        "Fenster rückwärts wechseln",
    "Snap the window left":
        "Fenster links andocken",
    "Snap the window right":
        "Fenster rechts andocken",
    "Snap the window up":
        "Fenster oben andocken",
    "Snap the window down":
        "Fenster unten andocken",
    "Maximize window":
        "Fenster maximieren",
    "Restore window":
        "Fenster wiederherstellen",
    "Previous virtual desktop":
        "Vorheriger virtueller Desktop",
    "Next virtual desktop":
        "Nächster virtueller Desktop",
    "Take a screenshot":
        "Screenshot aufnehmen",
    "Open the emoji picker":
        "Emoji-Auswahl öffnen",
    "Locks with the Windows 10 lock screen of this rice.":
        "Sperrt mit dem Windows-10-Sperrbildschirm dieses Rice.",
    "Accent color": "Akzentfarbe",
    "Display settings": "Anzeigeeinstellungen",
    "Personalize": "Anpassen",
    "Text Document": "Textdokument",
    "Switch Desktop Rice…": "Desktop-Rice wechseln…",
    "Choose either Luna, Meridian, or Windows 10 settings view": "Entweder Luna-, Meridian- oder Windows-10-Einstellungsansicht wählen",
    "Saved layout": "Gespeicherte Anordnung",
    "Volume": "Lautstärke",
    "Media": "Medien",
    "Keyboard": "Tastatur",
    "Power Schemes": "Energieschemas",
    "Advanced": "Erweitert",
    "Settings for this power scheme": "Einstellungen für dieses Energieschema",
    "Running on batteries": "Akku",
    "Change how the desktop looks the next time you log in":
        "Ändern, wie der Desktop bei der nächsten Anmeldung aussieht",
    "Connect to Wi-Fi and manage saved networks":
        "Mit einem WLAN verbinden und gespeicherte Netzwerke verwalten",
    "Change the volume and choose speakers or a microphone":
        "Lautstärke ändern und Lautsprecher oder Mikrofon wählen",
    "Change the screen resolution and size of items; a trial undoes itself unless you keep it":
        "Bildschirmauflösung und Größe der Elemente ändern; ein Test wird rückgängig gemacht, "
        "wenn Sie ihn nicht beibehalten",
    "Connect headsets, phones and other wireless devices":
        "Headsets, Telefone und andere Funkgeräte verbinden",
    "Choose when the screen turns off and when the computer stands by":
        "Festlegen, wann der Bildschirm ausgeschaltet wird und wann der Computer in den Standbymodus wechselt",
    "Set the time zone and keep the clock correct":
        "Zeitzone festlegen und die Uhr genau halten",
    "Make the computer easier to see and use":
        "Den Computer leichter sichtbar und bedienbar machen",
    "Choose how messages from programs are shown":
        "Festlegen, wie Meldungen von Programmen angezeigt werden",
    "Change the clock, the taskbar and the notification area":
        "Uhr, Taskleiste und Infobereich ändern",
    "Change the language and the keyboard layout":
        "Sprache und Tastaturlayout ändern",
    "Change your password": "Ihr Kennwort ändern",
    "See which updates are ready to install":
        "Anzeigen, welche Updates zur Installation bereitstehen",
    "See your printers and choose the default one":
        "Drucker anzeigen und den Standarddrucker wählen",
    "Choose the programs that open web pages, e-mail, folders and the terminal":
        "Programme für Webseiten, E-Mail, Ordner und das Terminal wählen",
    "Learn how this desktop works and where to find each setting":
        "Erfahren, wie dieser Desktop funktioniert und wo Sie jede Einstellung finden",
    # Drop-down values (P1-1 open item).
    "5 minutes": "5 Minuten",
    "10 minutes": "10 Minuten",
    "15 minutes": "15 Minuten",
    "30 minutes": "30 Minuten",
    "1 hour": "1 Stunde",
    "{} (custom)": "{} (benutzerdefiniert)",
    "Power Saver": "Energiesparmodus",
    "Balanced": "Ausbalanciert",
    "Performance": "Höchstleistung",
    "24-hour  ·  14:05": "24 Stunden  ·  14:05",
    "12-hour  ·  2:05 PM": "12 Stunden  ·  2:05 PM",
    # Window, navigation and categories.
    "Control Panel": "Systemsteuerung",
    "Control Panel · RiceBowl Luna": "Systemsteuerung · RiceBowl Luna",
    "RiceSpice · System settings": "RiceSpice · Systemeinstellungen",
    "RiceSpice {} settings": "RiceSpice – {}",
    "Choose a Control Panel task": "Wählen Sie eine Aufgabe der Systemsteuerung",
    "Pick a task below. Changes are applied after you confirm them.":
        "Wählen Sie unten eine Aufgabe. Änderungen werden erst nach Ihrer Bestätigung übernommen.",
    "Back to previous Control Panel view": "Zurück zur vorherigen Ansicht",
    "◀ Back": "◀ Zurück",
    "Forward ▶": "Weiter ▶",
    "Forward to next Control Panel view": "Weiter zur nächsten Ansicht",
    "Home": "Startseite",
    "Show all Control Panel settings": "Alle Einstellungen der Systemsteuerung anzeigen",
    "All settings": "Alle Einstellungen",
    "Find a setting…": "Einstellung suchen…",
    "Search available Control Panel pages": "Seiten der Systemsteuerung durchsuchen",
    "Control Panel Tasks": "Aufgaben der Systemsteuerung",
    "Switch to Classic View": "Zur klassischen Ansicht wechseln",
    "Switch to Category View": "Zur Kategorieansicht wechseln",
    "Switch Control Panel category or classic view":
        "Zwischen Kategorieansicht und klassischer Ansicht wechseln",
    "Classic View": "Klassische Ansicht",
    "Pick a category": "Wählen Sie eine Kategorie",
    "Open an individual settings applet.": "Öffnen Sie ein einzelnes Systemsteuerungssymbol.",
    "Pick a category to configure your computer.":
        "Wählen Sie eine Kategorie, um den Computer zu konfigurieren.",
    "Search settings": "Einstellungen suchen",
    "Search results": "Suchergebnisse",
    "No matching settings. Try Network, Sound, Display or Power.":
        "Keine passenden Einstellungen. Versuchen Sie Netzwerk, Sound, Anzeige oder Energie.",
    "Related controls": "Siehe auch",
    "Open a settings page": "Eine Einstellungsseite öffnen",
    "This settings page is unavailable": "Diese Einstellungsseite ist nicht verfügbar",
    "Unknown Control Panel category": "Unbekannte Kategorie der Systemsteuerung",
    "Unknown RiceSpice settings page": "Unbekannte RiceSpice-Einstellungsseite",
    "RiceSpice requires GTK3 introspection support": "RiceSpice benötigt GTK3-Introspection",
    "Working with system services…": "Systemdienste werden angesprochen…",
    "System request in progress; retry this action when it finishes.":
        "Eine Systemanfrage läuft; wiederholen Sie die Aktion danach.",
    "Another system request is still finishing…": "Eine andere Systemanfrage wird noch beendet…",
    "System request unavailable: settings window is closing":
        "Systemanfrage nicht möglich: Das Fenster wird geschlossen",
    "Unavailable or denied: {}": "Nicht verfügbar oder verweigert: {}",
    "Unavailable or denied": "Nicht verfügbar oder verweigert",
    "Unavailable": "Nicht verfügbar",
    "Appearance & desktop": "Darstellung und Desktop",
    "Hardware & connectivity": "Hardware und Verbindungen",
    "System & accessibility": "System und Eingabehilfen",
    # Classic RiceSpice sections.
    "Network": "Netzwerk",
    "NetworkManager connectivity and Wi-Fi radio": "NetworkManager-Verbindungen und WLAN-Funk",
    "Sound": "Sound",
    "Audio devices and media playback": "Audiogeräte und Medienwiedergabe",
    "Notifications": "Benachrichtigungen",
    "RicePop alerts and Do Not Disturb": "RicePop-Meldungen und „Nicht stören“",
    "Bluetooth": "Bluetooth",
    "Adapter and paired devices": "Adapter und gekoppelte Geräte",
    "Displays": "Bildschirme",
    "Monitors, scaling and arrangement": "Bildschirme, Skalierung und Anordnung",
    "Input": "Eingabe",
    "Accessibility": "Eingabehilfen",
    "Assistive preferences": "Einstellungen für Eingabehilfen",
    "Cursor size, text scale, high contrast and screen reader": "Zeigergröße, Textskalierung, hoher Kontrast und Screenreader",
    "Date & time": "Datum und Uhrzeit",
    "System clock and timezone preferences": "Systemuhr und Zeitzone",
    "Power & security": "Energie und Sicherheit",
    "Lock and suspend via system services": "Sperren und Standby über Systemdienste",
    "Rice & appearance": "Rice und Darstellung",
    "Next-login shell recipe selection": "Shell-Rezept für die nächste Anmeldung",
    "Language & region": "Sprache und Region",
    "System locale and keyboard layout": "Systemgebietsschema und Tastaturlayout",
    "User accounts": "Benutzerkonten",
    "Current user and password": "Aktueller Benutzer und Kennwort",
    "Updates": "Updates",
    "Pending package updates": "Ausstehende Paketupdates",
    "Printers": "Drucker",
    "CUPS print queues and default printer": "CUPS-Druckerwarteschlangen und Standarddrucker",
    "Default programs": "Standardprogramme",
    "Browser, mail, file manager and terminal": "Browser, E-Mail, Dateimanager und Terminal",
    # Luna (XP) categories.
    "Appearance and Themes": "Darstellung und Designs",
    "Choose the RiceBowl appearance for next login":
        "RiceBowl-Darstellung für die nächste Anmeldung wählen",
    "Network and Internet Connections": "Netzwerk- und Internetverbindungen",
    "Real Wi-Fi radio and saved connections": "Echter WLAN-Funk und gespeicherte Verbindungen",
    "Sounds and Audio Devices": "Sounds und Audiogeräte",
    "Real output, input and player controls": "Echte Aus- und Eingabe sowie Wiedergabesteuerung",
    "Display": "Anzeige",
    "Wayland displays, scaling and safe rollback":
        "Wayland-Bildschirme, Skalierung und sichere Rücknahme",
    "Pointer, touchpad, TrackPoint and keyboard repeat":
        "Zeiger, Touchpad, TrackPoint und Tastaturwiederholung",
    "Bluetooth Devices": "Bluetooth-Geräte",
    "Real adapter and paired devices": "Echter Adapter und gekoppelte Geräte",
    "Performance and Maintenance": "Leistung und Wartung",
    "Power profiles and session controls": "Energieprofile und Sitzungssteuerung",
    "Date, Time and Regional Options": "Datum, Uhrzeit und Regionaleinstellungen",
    "Time zone and time synchronization": "Zeitzone und Zeitsynchronisierung",
    "Accessibility Options": "Eingabehilfen",
    "Assistive preferences for next login": "Eingabehilfen für die nächste Anmeldung",
    "RicePop history and banner preferences": "RicePop-Verlauf und Bannereinstellungen",
    "Taskbar and Start Menu": "Taskleiste und Startmenü",
    "XP panel actions and notification area": "XP-Taskleistenaktionen und Infobereich",
    "Language and Regional Settings": "Regions- und Sprachoptionen",
    "User Accounts": "Benutzerkonten",
    "Current user and password change": "Aktueller Benutzer und Kennwortänderung",
    "Automatic Updates": "Automatische Updates",
    "Pending package updates and the update tool": "Ausstehende Paketupdates und Updateprogramm",
    "Printers and Faxes": "Drucker und Faxgeräte",
    "Default browser, mail, file manager and terminal":
        "Standardbrowser, E-Mail, Dateimanager und Terminal",
    "Help and Support": "Hilfe und Support",
    "How this desktop works and where each setting lives":
        "Wie dieser Desktop funktioniert und wo welche Einstellung ist",
    "Desktop style, monitors and taskbar": "Desktopstil, Bildschirme und Taskleiste",
    "Wi-Fi, saved connections and Bluetooth": "WLAN, gespeicherte Verbindungen und Bluetooth",
    "Sounds, Speech, and Audio Devices": "Sounds, Sprachein-/ausgabe und Audiogeräte",
    "Playback, recording and notifications": "Wiedergabe, Aufnahme und Benachrichtigungen",
    "Power, date and time, language and updates": "Energie, Datum und Uhrzeit, Sprache und Updates",
    "Make the desktop easier to use": "Den Desktop leichter bedienbar machen",
    # Common controls.
    "Apply": "Übernehmen",
    "Apply ": "Übernehmen: ",
    "Cancel": "Abbrechen",
    "Lock or stand by now": "Jetzt sperren oder in Standby",
    "Close this page. Pending changes are applied first; settings that "
    "were applied earlier stay applied.":
        "Diese Seite schließen. Ausstehende Änderungen werden zuvor übernommen; "
        "bereits übernommene Einstellungen bleiben bestehen.",
    "Close this page without applying pending changes. Settings that "
    "were already applied stay applied.":
        "Diese Seite schließen, ohne ausstehende Änderungen zu übernehmen. "
        "Bereits übernommene Einstellungen bleiben bestehen.",
    "Nothing to apply here: each setting on this page takes effect "
    "when you change it or press its own button.":
        "Hier gibt es nichts zu übernehmen: Jede Einstellung dieser Seite "
        "wirkt, sobald Sie sie ändern oder ihre eigene Schaltfläche drücken.",
    "Nothing to apply yet: change a setting first.":
        "Noch nichts zu übernehmen: Ändern Sie zuerst eine Einstellung.",
    "Connect": "Verbinden",
    "Password…": "Kennwort…",
    "Connect ": "Verbinden: ",
    "Disconnect": "Trennen",
    "Disconnect ": "Trennen: ",
    "Connected": "Verbunden",
    "Disconnected": "Getrennt",
    "Open": "Öffnen",
    "Open ": "Öffnen: ",
    "Opens ": "Öffnet ",
    "Browse ": "Durchsuchen: ",
    "Refresh": "Aktualisieren",
    "Check again": "Erneut prüfen",
    "Never": "Nie",
    "{} hours": "{} Stunden",
    "1 minute": "1 Minute",
    "{} minutes": "{} Minuten",
    "{} seconds": "{} Sekunden",
    "Off": "Aus",
    "On": "Ein",
    "Next": "Weiter",
    "Previous": "Zurück",
    "Current": "Aktuell",
    "Current: ": "Aktuell: ",
    "Current: {}, scale {}, position {},{}": "Aktuell: {}, Skalierung {}, Position {},{}",
    "Selected: ": "Ausgewählt: ",
    "Preview: ": "Vorschau: ",
    "Running now: ": "Jetzt aktiv: ",
    "Next login: ": "Nächste Anmeldung: ",
    "This session: ": "Diese Sitzung: ",
    "Current state: ": "Aktueller Zustand: ",
    "Groups: ": "Gruppen: ",
    "Use at next login": "Bei der nächsten Anmeldung verwenden",
    "Applied to this session": "Auf diese Sitzung angewendet",
    "Saved, but not applied to this session: {}": "Gespeichert, aber nicht auf diese Sitzung angewendet: {}",
    "This setting is not yet implemented directly by RiceSpice.":
        "Diese Einstellung wird von RiceSpice noch nicht direkt umgesetzt.",
    "No compatible settings application installed": "Kein passendes Einstellungsprogramm installiert",
    "Open system settings…": "Systemeinstellungen öffnen…",
    "System settings launch requested": "Systemeinstellungen werden gestartet",
    "Available system editor: ": "Verfügbarer Systemeditor: ",
    "External editor launched": "Externer Editor gestartet",
    "No {} is installed.": "Kein {} installiert.",
    # Network.
    "Turning Wi-Fi off can disconnect an active network session.":
        "Ausschalten des WLANs kann eine aktive Netzwerkverbindung trennen.",
    "Refresh visible networks": "Sichtbare Netzwerke aktualisieren",
    "Wi-Fi radio: enabled": "WLAN-Funk: eingeschaltet",
    "Wi-Fi radio: disabled": "WLAN-Funk: ausgeschaltet",
    "Enable Wi-Fi": "WLAN einschalten",
    "Disable Wi-Fi": "WLAN ausschalten",
    "Visible networks": "Sichtbare Netzwerke",
    "Enable Wi-Fi to look for networks.": "Schalten Sie das WLAN ein, um Netzwerke zu suchen.",
    "No networks reported. Try Refresh; scanning may be unavailable.":
        "Keine Netzwerke gemeldet. „Aktualisieren“ versuchen; die Suche ist evtl. nicht verfügbar.",
    "Switch Wi-Fi from {} to {}?": "WLAN von {} zu {} wechseln?",
    "Connect to {}": "Verbinden mit {}",
    "Wi-Fi password": "WLAN-Kennwort",
    "Password for {}": "Kennwort für {}",
    "Password for ": "Kennwort für ",
    "Enter password for {}": "Kennwort für {} eingeben",
    "Enterprise Wi-Fi and VPN enrollment": "Unternehmens-WLAN und VPN einrichten",
    "Add enterprise Wi-Fi profile…": "Unternehmens-WLAN-Profil hinzufügen…",
    "Saved Ethernet, Wi-Fi and VPN profiles": "Gespeicherte Ethernet-, WLAN- und VPN-Profile",
    "Saved Ethernet and Wi-Fi profiles": "Gespeicherte Ethernet- und WLAN-Profile",
    "No VPN connection is set up. Import an OpenVPN (.ovpn) or WireGuard (.conf) file to add one.":
        "Es ist keine VPN-Verbindung eingerichtet. Importieren Sie eine OpenVPN-Datei (.ovpn) "
        "oder WireGuard-Datei (.conf), um eine hinzuzufügen.",
    "Connecting may interrupt an active network or tunnel. An imported profile is not activated automatically.":
        "Das Verbinden kann ein aktives Netzwerk oder einen Tunnel unterbrechen. Ein importiertes Profil wird nicht automatisch aktiviert.",
    "Network profiles unavailable: {}": "Netzwerkprofile nicht verfügbar: {}",
    "No supported saved profiles were reported.": "Keine unterstützten gespeicherten Profile gemeldet.",
    "Connect with 802.1X password: ": "Mit 802.1X-Kennwort verbinden: ",
    "NetworkManager editor launched": "NetworkManager-Editor gestartet",
    "Add enterprise Wi-Fi": "Unternehmens-WLAN hinzufügen",
    "Save profile": "Profil speichern",
    "Wi-Fi SSID": "WLAN-SSID",
    "Network username": "Netzwerk-Benutzername",
    "Absolute path, otherwise system CAs": "Absoluter Pfad, sonst System-Zertifizierungsstellen",
    "Authentication": "Authentifizierung",
    "Enterprise EAP authentication method": "EAP-Authentifizierungsmethode (Unternehmen)",
    "Choose an enterprise authentication method": "Wählen Sie eine Authentifizierungsmethode",
    "Enterprise Wi-Fi password": "Unternehmens-WLAN-Kennwort",
    "Enterprise network password": "Kennwort für das Unternehmensnetzwerk",
    "Import VPN configuration": "VPN-Konfiguration importieren",
    "Import profile": "Profil importieren",
    # Sound.
    "Refresh devices and players": "Geräte und Player aktualisieren",
    "Current audio and media state": "Aktueller Audio- und Medienstatus",
    "Playback and recording devices": "Wiedergabe- und Aufnahmegeräte",
    "Audio devices unavailable: {}": "Audiogeräte nicht verfügbar: {}",
    "Output": "Ausgabe",
    "Microphone": "Mikrofon",
    "No devices available": "Keine Geräte verfügbar",
    "Select an available device first": "Wählen Sie zuerst ein verfügbares Gerät",
    "Set default {}": "Standard festlegen: {}",
    "Master volume": "Gesamtlautstärke",
    "Volume unavailable: {}": "Lautstärke nicht verfügbar: {}",
    "Output volume": "Ausgabelautstärke",
    "Microphone volume": "Mikrofonlautstärke",
    "Mute ": "Ton aus: ",
    "Unmute ": "Ton ein: ",
    "Volume and output per application": "Lautstärke und Ausgabe je Programm",
    "Application playback controls unavailable: {}": "Wiedergabesteuerung je Programm nicht verfügbar: {}",
    "No active playback streams. Start audio in an application and refresh this page.":
        "Keine aktive Wiedergabe. Starten Sie Audio in einem Programm und aktualisieren Sie die Seite.",
    "This stream has no verifiable audio client. Controls are unavailable; refresh after reconnecting.":
        "Dieser Datenstrom hat keinen überprüfbaren Audioclient. Keine Steuerung möglich; nach erneuter Verbindung aktualisieren.",
    "Choose an output device for ": "Ausgabegerät wählen für ",
    "Move ": "Verschieben: ",
    "Set ": "Festlegen: ",
    "Now playing": "Aktuelle Wiedergabe",
    "Media session unavailable: ": "Mediensitzung nicht verfügbar: ",
    "No MPRIS-compatible media player is running.": "Kein MPRIS-kompatibler Mediaplayer läuft.",
    "Pause": "Pause",
    "Play": "Wiedergabe",
    "Playing": "Wird wiedergegeben",
    "PlayPause": "Wiedergabe/Pause",
    # Bluetooth.
    "Refresh Bluetooth devices": "Bluetooth-Geräte aktualisieren",
    "Bluetooth adapter: on": "Bluetooth-Adapter: ein",
    "Bluetooth adapter: off": "Bluetooth-Adapter: aus",
    "Turn Bluetooth off": "Bluetooth ausschalten",
    "Turn Bluetooth on": "Bluetooth einschalten",
    "Known devices": "Bekannte Geräte",
    "No known devices. Pairing is handled by a Bluetooth agent.":
        "Keine bekannten Geräte. Das Koppeln übernimmt ein Bluetooth-Agent.",
    # Power options.
    "When the computer is idle": "Wenn der Computer inaktiv ist",
    "Lock the computer after": "Computer sperren nach",
    "Plugged in": "Netzbetrieb",
    "On battery": "Akkubetrieb",
    "Plugged in: ": "Netzbetrieb: ",
    "On battery: ": "Akkubetrieb: ",
    "Turn off the screen after": "Bildschirm ausschalten nach",
    "Stand by after": "Standby nach",
    "Stand by": "Standby",
    "When the lid is closed": "Beim Schließen des Deckels",
    "When the lid or power button is used": "Bei Deckel oder Netzschalter",
    "When the power button is pressed": "Beim Drücken des Netzschalters",
    "Ask what to do": "Nachfragen",
    "Do nothing": "Nichts unternehmen",
    "Applies from the next RiceBowl login. Timeouts for plugged in or on battery are chosen by the power source when you log in. Locking is also done before every stand by.":
        "Gilt ab der nächsten RiceBowl-Anmeldung. Die Zeiten für Netz- oder Akkubetrieb richten sich nach der Stromquelle beim Anmelden. Vor jedem Standby wird außerdem gesperrt.",
    "Save power options for next login": "Energieoptionen für die nächste Anmeldung speichern",
    "Unavailable: wlopm (screen power control) is not installed, so the screen is never turned off.":
        "Nicht verfügbar: wlopm (Bildschirmenergie) ist nicht installiert, der Bildschirm wird daher nie ausgeschaltet.",
    "The saved energy settings are damaged and were ignored. Save them again in the settings under Power.":
        "Die gespeicherten Energieeinstellungen sind beschädigt und wurden ignoriert. In den Einstellungen unter Energie bitte neu speichern.",
    "Energy profile": "Energieprofil",
    "Apply energy profile": "Energieprofil übernehmen",
    "Select a power profile first": "Wählen Sie zuerst ein Energieprofil",
    "No supported power-profile service or active profile available.":
        "Kein unterstützter Energieprofildienst oder aktives Profil verfügbar.",
    "Refresh power state": "Energiestatus aktualisieren",
    "Battery: ": "Akku: ",
    "Battery": "Akku",
    "No battery detected": "Kein Akku erkannt",
    "Lock screen": "Computer sperren",
    "Lock screen launched": "Bildschirmsperre gestartet",
    "Lock the current desktop or request a system suspend.":
        "Den Desktop sperren oder den Standbymodus anfordern.",
    "Suspend computer…": "Standby…",
    "Suspend this computer now?": "Computer jetzt in den Standbymodus versetzen?",
    "Suspend requested": "Standby angefordert",
    "Suspend is disabled in nested preview": "Standby ist in der Vorschau deaktiviert",
    # Region, users, updates, printers, defaults.
    "Language and locale": "Sprache und Gebietsschema",
    "System locale: ": "Systemgebietsschema: ",
    "The locale is shown from systemd-localed. Changing the interface language needs installed language packs and is not done here.":
        "Das Gebietsschema stammt von systemd-localed. Zum Ändern der Oberflächensprache sind Sprachpakete nötig; das geschieht nicht hier.",
    "Keyboard layout": "Tastaturlayout",
    "Game controller": "Gamecontroller",
    "Controller": "Controller",
    "Use a game controller as mouse and keyboard":
        "Gamecontroller als Maus und Tastatur verwenden",
    "This needs riceplate-native, which is not installed.":
        "Dafür wird riceplate-native gebraucht, das nicht installiert ist.",
    "Connected: {}": "Verbunden: {}",
    "No permission to read {}": "Keine Berechtigung, {} zu lesen",
    "No game controller is connected.": "Kein Gamecontroller verbunden.",
    "Left stick: pointer. Right stick: scroll. Bottom button (A): click and drag. Left button (X): right click. Top button (Y): Enter. Right button (B): Escape.":
        "Linker Stick: Mauszeiger. Rechter Stick: Scrollen. Untere Taste (A): Klicken und Ziehen. Linke Taste (X): Rechtsklick. Obere Taste (Y): Eingabe. Rechte Taste (B): Escape.",
    "D-pad: arrow keys. Shoulder buttons: previous and next field. Start: start menu. Select: last window. Triggers: slower and faster pointer.":
        "Steuerkreuz: Pfeiltasten. Schultertasten: voriges und nächstes Feld. Start: Startmenü. Select: letztes Fenster. Trigger: Zeiger langsamer und schneller.",
    "While a game, Steam or a browser uses the controller, it does not move the desktop.":
        "Solange ein Spiel, Steam oder ein Browser den Controller benutzt, steuert er den Desktop nicht.",
    "Game controller switched on": "Gamecontroller eingeschaltet",
    "Game controller switched off": "Gamecontroller ausgeschaltet",
    "Mirror screens": "Bildschirme spiegeln",
    "{} repeats the picture of {}. Size and position are chosen automatically; end the mirroring to change them yourself.":
        "{} zeigt das Bild von {}. Größe und Position werden automatisch gewählt; beende das Spiegeln, um sie selbst zu ändern.",
    "Stop mirroring": "Spiegeln beenden",
    "Turn on a second monitor first.": "Schalte zuerst einen zweiten Bildschirm ein.",
    "Every monitor shows what {} shows, for example on a projector. Black bars appear where the shapes differ.":
        "Jeder Bildschirm zeigt, was {} zeigt, zum Beispiel auf einem Beamer. Bei anderem Seitenverhältnis entstehen schwarze Balken.",
    "Show the same picture on all monitors": "Auf allen Bildschirmen dasselbe zeigen",
    "The monitors are too different to show the same picture":
        "Die Bildschirme sind zu verschieden, um dasselbe Bild zu zeigen",
    "Mirroring needs two monitors": "Zum Spiegeln braucht es zwei Bildschirme",
    "Mirroring could not be verified": "Das Spiegeln ließ sich nicht bestätigen",
    "Firewall": "Firewall",
    "No firewall is installed. Install the package ufw to use this switch.":
        "Es ist keine Firewall installiert. Installiere das Paket ufw, um diesen Schalter zu benutzen.",
    "No firewall is installed": "Es ist keine Firewall installiert",
    "Turn on the firewall?": "Firewall einschalten?",
    "Remote access by SSH is running on this computer. The firewall may block it unless a rule allows it.":
        "Auf diesem Computer läuft der Fernzugriff per SSH. Die Firewall kann ihn sperren, wenn keine Regel ihn erlaubt.",
    "Turn off the firewall?": "Firewall ausschalten?",
    "Other devices in the network can then reach every open service of this computer.":
        "Andere Geräte im Netzwerk erreichen dann jeden offenen Dienst dieses Computers.",
    "Block unasked connections from outside": "Ungefragte Verbindungen von außen sperren",
    "Use the firewall": "Firewall benutzen",
    "Firewall switched on": "Firewall eingeschaltet",
    "Firewall switched off": "Firewall ausgeschaltet",
    "The firewall's own rules let connections from outside in by default.":
        "Die eigenen Regeln der Firewall lassen Verbindungen von außen standardmäßig zu.",
    "Uses {} with its existing rules and stays after a restart. Surfing, mail and games keep working; sharing files or a printer from this computer may need a rule.":
        "Benutzt {} mit den vorhandenen Regeln und bleibt nach einem Neustart so. Surfen, Mail und Spiele gehen weiter; wer von diesem Computer Dateien oder einen Drucker freigibt, braucht eventuell eine Regel.",
    "The firewall did not change its state": "Die Firewall hat ihren Zustand nicht geändert",
    "Touchpad gestures": "Touchpad-Gesten",
    "Control the desktop with three fingers": "Desktop mit drei Fingern steuern",
    "Touchpad gestures switched on": "Touchpad-Gesten eingeschaltet",
    "Touchpad gestures switched off": "Touchpad-Gesten ausgeschaltet",
    "Restart the computer once after installing RiceBowl.":
        "Starte den Computer nach der Installation von RiceBowl einmal neu.",
    "No touchpad that recognises three fingers was found.":
        "Es wurde kein Touchpad gefunden, das drei Finger erkennt.",
    "Swipe down: show the desktop. Swipe up: bring the windows back.":
        "Nach unten wischen: Desktop zeigen. Nach oben wischen: Fenster zurückholen.",
    "Swipe up: all windows. Swipe down: show the desktop. Swipe left or right: next or previous desktop.":
        "Nach oben wischen: alle Fenster. Nach unten: Desktop zeigen. Nach links oder rechts: nächster oder voriger Desktop.",
    "Game mode": "Spielemodus",
    "Full power and no notifications while playing":
        "Volle Leistung und keine Benachrichtigungen beim Spielen",
    "Game mode switched on": "Spielemodus eingeschaltet",
    "Game mode switched off": "Spielemodus ausgeschaltet",
    "Uses the performance profile and Do Not Disturb. Switching it off brings back what was set before.":
        "Benutzt das Leistungsprofil und „Nicht stören“. Beim Ausschalten kommt zurück, was vorher eingestellt war.",
    "This computer has no performance profile.": "Dieser Computer hat kein Leistungsprofil.",
    "Firmware": "Firmware",
    "Updates from the makers for the BIOS and connected devices. Each one is installed on its own, never with the other updates.":
        "Updates der Hersteller für BIOS und angeschlossene Geräte. Jedes wird einzeln installiert, nie zusammen mit den anderen Updates.",
    "Check for firmware updates": "Nach Firmware-Updates suchen",
    "No firmware updates found.": "Keine Firmware-Updates gefunden.",
    "Install firmware for {}?": "Firmware für {} installieren?",
    "Keep the charger connected and do not switch the computer or the device off until it is finished. A firmware update cannot be undone here.":
        "Lass das Ladegerät angeschlossen und schalte weder Computer noch Gerät aus, bis es fertig ist. Ein Firmware-Update lässt sich hier nicht rückgängig machen.",
    "Shut the computer down to finish.": "Fahre den Computer herunter, um es abzuschließen.",
    "Firmware prepared": "Firmware vorbereitet",
    "Firmware installed": "Firmware installiert",
    "Connect the charger first.": "Schließe zuerst das Ladegerät an.",
    "Charge the battery first.": "Lade zuerst den Akku.",
    "Charge the device first.": "Lade zuerst das Gerät.",
    "Open the lid first.": "Öffne zuerst den Deckel.",
    "Connect a screen first.": "Schließe zuerst einen Bildschirm an.",
    "The device cannot be reached. Connect it or switch it on.":
        "Das Gerät ist nicht erreichbar. Schließe es an oder schalte es ein.",
    "Already prepared. Restart the computer to finish.":
        "Schon vorbereitet. Starte den Computer neu, um es abzuschließen.",
    "An update is already running.": "Es läuft bereits ein Update.",
    "This device cannot be updated right now.": "Dieses Gerät kann gerade nicht aktualisiert werden.",
    "The offered firmware has changed. Check again.":
        "Die angebotene Firmware hat sich geändert. Suche erneut.",
    "fwupd gave an answer that RiceBowl does not understand":
        "fwupd hat eine Antwort gegeben, die RiceBowl nicht versteht",
    "Startup apps": "Autostart-Apps",
    "Wallpaper per screen": "Hintergrundbild pro Bildschirm",
    "Refresh Focus assist state": "Status des Benachrichtigungsassistenten aktualisieren",
    "Night light unavailable": "Nachtmodus nicht verfügbar",
    "Night light schedule": "Zeitplan für den Nachtmodus",
    "Device specifications": "Gerätespezifikationen",
    "Back": "Zurück",
    "Your computer is up to date": "Dein Computer ist auf dem neuesten Stand",
    "Shell menus, the Dock, Launchpad, RiceBowl window fades and GTK app animations change at once instead of animating. Third-party window movement remains owned by the compositor.":
        "Menüs, Dock, Launchpad, das Ein- und Ausblenden von RiceBowl-Fenstern und GTK-Apps wechseln sofort statt animiert. Bewegungen fremder Fenster bestimmt weiterhin der Compositor.",
    "Touch and rotation": "Touch und Drehung",
    "Touch: tap clicks, holding for half a second right-clicks.": "Touch: Tippen klickt, eine halbe Sekunde halten ist ein Rechtsklick.",
    "Rotate the screen automatically": "Bildschirm automatisch drehen",
    "Off by default. Uses the built-in display only.": "Standardmäßig aus. Betrifft nur das eingebaute Display.",
    "Apply rotation setting": "Drehungseinstellung übernehmen",
    "Open on-screen keyboard": "Bildschirmtastatur öffnen",
    "On-screen keyboard started: {}": "Bildschirmtastatur gestartet: {}",
    "No on-screen keyboard is installed (wvkbd, squeekboard or onboard).": "Keine Bildschirmtastatur installiert (wvkbd, squeekboard oder onboard).",
    "Auto-rotate needs iio-sensor-proxy (monitor-sensor), which is not installed": "Die automatische Drehung benötigt iio-sensor-proxy (monitor-sensor), das nicht installiert ist",
    "Auto-rotate needs wlr-randr, which is not installed": "Die automatische Drehung benötigt wlr-randr, das nicht installiert ist",
    "The iio-sensor-proxy service does not answer": "Der Dienst iio-sensor-proxy antwortet nicht",
    "No accelerometer was found": "Es wurde kein Beschleunigungssensor gefunden",
    "No on-screen keyboard is installed": "Keine Bildschirmtastatur installiert",
    "The on-screen keyboard could not be started": "Die Bildschirmtastatur konnte nicht gestartet werden",
    "Cannot open touch preferences": "Touch-Einstellungen können nicht geöffnet werden",
    "Unsafe touch preferences file": "Unsichere Datei der Touch-Einstellungen",
    "Unsafe touch preference directory": "Unsicheres Verzeichnis der Touch-Einstellungen",
    "Invalid touch preferences": "Ungültige Touch-Einstellungen",
    "Keyboard layout for this session": "Tastaturlayout für diese Sitzung",
    "Switch layout for this session": "Layout für diese Sitzung umschalten",
    "Keyboard layout of this session set to {}": "Tastaturlayout dieser Sitzung auf {} gestellt",
    "System-wide keyboard layout (all sessions)": "Systemweites Tastaturlayout (alle Sitzungen)",
    "Apply as system-wide layout": "Als systemweites Layout übernehmen",
    "Optional. Changes the layout for every session and login, including XFCE, and needs administrator authorization. The running session keeps its layout until you log in again.":
        "Optional. Ändert das Layout für alle Sitzungen und Anmeldungen, auch XFCE, und erfordert Administratorrechte. Die laufende Sitzung behält ihr Layout bis zur nächsten Anmeldung.",
    "Applies now and ends with this session; nothing else is changed. The taskbar indicator shows the active layout.":
        "Gilt sofort und endet mit dieser Sitzung; sonst wird nichts geändert. Die Anzeige in der Taskleiste zeigt das aktive Layout.",
    "Switch key: Ctrl+Alt+K cycles {}": "Umschalttaste: Strg+Alt+K wechselt zwischen {}",
    "Not inside a running RiceBowl session": "Nicht in einer laufenden RiceBowl-Sitzung",
    "This session has no switchable keyboard layout": "Diese Sitzung hat kein umschaltbares Tastaturlayout",
    "Open the Control Panel inside the RiceBowl labwc session to switch the layout without logging out.":
        "Öffnen Sie die Systemsteuerung in der RiceBowl-labwc-Sitzung, um das Layout ohne Abmelden umzuschalten.",
    "Apply keyboard layout": "Tastaturlayout übernehmen",
    "Select a keyboard layout first": "Wählen Sie zuerst ein Tastaturlayout",
    "No layout list is available from this system.": "Dieses System liefert keine Layoutliste.",
    "Keyboard layout set to {}; applies at next login": "Tastaturlayout {} festgelegt; gilt ab der nächsten Anmeldung",
    "Changing this affects the whole system and may require polkit authorization.":
        "Diese Änderung betrifft das ganze System und kann eine polkit-Berechtigung erfordern.",
    "User ID {} · home {} · shell {}": "Benutzer-ID {} · Basisordner {} · Shell {}",
    "Change my password…": "Eigenes Kennwort ändern…",
    "Password change unavailable: no terminal with passwd is installed. Run passwd in a terminal.":
        "Kennwortänderung nicht verfügbar: kein Terminal mit passwd installiert. Führen Sie passwd in einem Terminal aus.",
    "Password prompt opened in {}": "Kennwortabfrage in {} geöffnet",
    "Pending updates come from the package lists already on this computer; nothing is downloaded or installed here.":
        "Ausstehende Updates stammen aus den Paketlisten auf diesem Computer; hier wird nichts heruntergeladen oder installiert.",
    "No pending updates in the current package lists": "Keine ausstehenden Updates in den aktuellen Paketlisten",
    "No update tool is installed; run apt in a terminal to install updates.":
        "Kein Updateprogramm installiert; installieren Sie Updates mit apt in einem Terminal.",
    "Installed printers": "Installierte Drucker",
    "No printers are installed.": "Es sind keine Drucker installiert.",
    "Default printer": "Standarddrucker",
    "Set as default printer": "Als Standarddrucker festlegen",
    "Select a printer first": "Wählen Sie zuerst einen Drucker",
    "Refresh printers": "Drucker aktualisieren",
    "Add or change printers…": "Drucker hinzufügen oder ändern…",
    "Adding a printer needs system-config-printer, which is not installed.":
        "Zum Hinzufügen eines Druckers wird system-config-printer benötigt; es ist nicht installiert.",
    "Select a program first": "Wählen Sie zuerst ein Programm",
    "Web browser": "Webbrowser",
    "E-mail": "E-Mail",
    "E-Mail": "E-Mail",
    "File manager": "Dateimanager",
    "Terminal": "Terminal",
    "Default Applications": "Standardprogramme",
    "The {} default changed; refresh and retry": "Der Standard für {} wurde geändert; aktualisieren und erneut versuchen",
    "Unknown default-program role": "Unbekannte Standardprogrammrolle",
    # Help page.
    "This is the help that ships with RiceBowl. It is read from this computer; no online account or service is needed.":
        "Dies ist die Hilfe, die mit RiceBowl geliefert wird. Sie wird von diesem Computer gelesen; kein Onlinekonto oder -dienst ist nötig.",
    "Start menu": "Startmenü",
    "Programs: All Programs lists the installed applications, grouped by category.":
        "Programme: „Alle Programme“ zeigt die installierten Programme nach Kategorien.",
    "Documents: My Documents, My Recent Documents (from your recently-used list), My Pictures and My Music open real folders; a missing folder is greyed out.":
        "Dokumente: „Eigene Dateien“, „Zuletzt verwendete Dokumente“ (aus Ihrer Verlaufsliste), „Eigene Bilder“ und „Eigene Musik“ öffnen echte Ordner; ein fehlender Ordner ist abgeblendet.",
    "Settings: Control Panel, Network Connections, Printers and Faxes (only with a print service) and Taskbar and Start Menu.":
        "Einstellungen: Systemsteuerung, Netzwerkverbindungen, Drucker und Faxgeräte (nur mit Druckdienst) sowie Taskleiste und Startmenü.",
    "Search covers programs, menu actions and recent documents. It does not index file contents or the whole disk.":
        "„Suchen“ durchsucht Programme, Menüeinträge und zuletzt verwendete Dokumente, keine Dateiinhalte und nicht die ganze Festplatte.",
    "Run starts a typed command without a shell. Log Off and Turn Off Computer (Stand By, Restart, Turn Off) ask first and use the system's own permissions; an option that is not allowed here is shown as unavailable.":
        "„Ausführen“ startet einen eingegebenen Befehl ohne Shell. „Abmelden“ und „Ausschalten“ (Standby, Neu starten, Ausschalten) fragen zuerst nach und nutzen die Berechtigungen des Systems; was hier nicht erlaubt ist, wird als nicht verfügbar angezeigt.",
    "Time zone and clock are on the Date and Time page.": "Zeitzone und Uhr finden Sie unter „Datum und Uhrzeit“.",
    # Taskbar and clock.
    "The native XP taskbar shows your running windows, application tray and live system indicators.":
        "Die XP-Taskleiste zeigt laufende Fenster, den Infobereich und aktuelle Systemanzeigen.",
    "Taskbar behavior": "Taskleistenverhalten",
    "Automatically hide the taskbar": "Taskleiste automatisch ausblenden",
    "Show Quick Launch buttons": "Schnellstartleiste anzeigen",
    "Apply taskbar options": "Taskleistenoptionen übernehmen",
    "Save taskbar options for next Luna login": "Taskleistenoptionen für die nächste Luna-Anmeldung speichern",
    "Retry taskbar preferences": "Taskleisteneinstellungen erneut laden",
    "Taskbar preferences unavailable: {}": "Taskleisteneinstellungen nicht verfügbar: {}",
    "Quick Launch exposes Apps, Terminal and Show Desktop. Auto-hide reduces the panel to a 3-pixel edge handle; enter the edge to reveal it. ":
        "Die Schnellstartleiste zeigt Programme, Terminal und „Desktop anzeigen“. Automatisches Ausblenden verkleinert die Leiste auf einen 3 Pixel breiten Rand; zum Einblenden an den Rand zeigen. ",
    "Both change in the running taskbar as soon as you apply them, without changing other rices.":
        "Beides ändert sich in der laufenden Taskleiste sofort beim Übernehmen, ohne andere Rices zu ändern.",
    "Both apply at the next Luna session, without changing other rices.":
        "Beides gilt ab der nächsten Luna-Sitzung, ohne andere Rices zu ändern.",
    "Taskbar position is specified by the selected Rice recipe; drag-to-reposition and a separate Lock taskbar switch are not supported.":
        "Die Position der Taskleiste legt das gewählte Rice-Rezept fest; Verschieben per Ziehen und ein eigener Schalter „Taskleiste fixieren“ werden nicht unterstützt.",
    "Start favorites and recent programs are managed in the Start menu. Per-app icon visibility is provider-owned; no false toggles are shown.":
        "Favoriten und zuletzt verwendete Programme werden im Startmenü verwaltet. Die Sichtbarkeit einzelner Infobereichsymbole bestimmt das jeweilige Programm; es werden keine Scheinschalter gezeigt.",
    "Luna clock format": "Uhrzeitformat (Luna)",
    "Clock": "Uhr",
    "Choose the time format shown in the native Luna taskbar. ":
        "Wählen Sie das Uhrzeitformat der Luna-Taskleiste. ",
    "It changes in the running taskbar as soon as you apply it; other rices are not changed.":
        "Es ändert sich in der laufenden Taskleiste sofort beim Übernehmen; andere Rices bleiben unverändert.",
    "This applies when Luna is next started; the current desktop and other rices are not changed.":
        "Dies gilt beim nächsten Start von Luna; der aktuelle Desktop und andere Rices bleiben unverändert.",
    "Apply clock format": "Uhrzeitformat übernehmen",
    "Save clock format for next Luna login": "Uhrzeitformat für die nächste Luna-Anmeldung speichern",
    "Choose a valid clock format": "Wählen Sie ein gültiges Uhrzeitformat",
    "Current saved clock format: {}": "Gespeichertes Uhrzeitformat: {}",
    "Clock preferences unavailable: {}": "Uhrzeiteinstellungen nicht verfügbar: {}",
    "Retry clock preferences": "Uhrzeiteinstellungen erneut laden",
    # Date and time.
    "System timezone: ": "Systemzeitzone: ",
    "System timezone is already ": "Die Systemzeitzone ist bereits ",
    "Search for a timezone": "Zeitzone suchen",
    "Search system timezones": "Systemzeitzonen durchsuchen",
    "Type to find a timezone; current selection is unchanged.":
        "Tippen Sie, um eine Zeitzone zu finden; die aktuelle Auswahl bleibt.",
    "No matching system timezones.": "Keine passenden Systemzeitzonen.",
    "More matches exist; refine the search.": "Es gibt weitere Treffer; verfeinern Sie die Suche.",
    "Apply system timezone": "Systemzeitzone übernehmen",
    "Refresh timezone": "Zeitzone aktualisieren",
    "Changes to the system timezone require authorization from the OS.":
        "Änderungen der Systemzeitzone erfordern eine Berechtigung des Betriebssystems.",
    "Automatic clock synchronization": "Automatische Uhrzeitsynchronisierung",
    "Enable automatic time": "Automatische Uhrzeit einschalten",
    "Disable automatic time": "Automatische Uhrzeit ausschalten",
    "Disable system-wide automatic time synchronization?":
        "Systemweite automatische Zeitsynchronisierung ausschalten?",
    "System time synchronization state is unavailable.": "Status der Zeitsynchronisierung ist nicht verfügbar.",
    "This system does not offer an automatic time service.": "Dieses System bietet keinen automatischen Zeitdienst.",
    "Local system date and time": "Lokales Systemdatum und -uhrzeit",
    "Set local system date and time": "Lokales Systemdatum und -uhrzeit festlegen",
    "Only when automatic time is disabled. This changes the whole computer clock and can affect TLS, logs and running services.":
        "Nur bei ausgeschalteter automatischer Uhrzeit. Dies ändert die Uhr des ganzen Computers und kann TLS, Protokolle und laufende Dienste beeinflussen.",
    "Set the entire computer's local clock to {}?": "Die Uhr des ganzen Computers auf {} stellen?",
    "System clock set and verified: {}": "Systemuhr gestellt und geprüft: {}",
    "Open alternate system date settings…": "Andere Datumseinstellungen öffnen…",
    # Appearance and accessibility.
    "Rice recipe for the next Wayland login": "Rice-Rezept für die nächste Wayland-Anmeldung",
    "Rice selection unavailable: {}": "Rice-Auswahl nicht verfügbar: {}",
    "Restore previous next-login rice": "Vorheriges Rice für die nächste Anmeldung wiederherstellen",
    "Changes here apply at the next RiceBowl Wayland login, not immediately. The running desktop is shown separately.":
        "Änderungen gelten ab der nächsten RiceBowl-Wayland-Anmeldung, nicht sofort. Der laufende Desktop wird getrennt angezeigt.",
    "Desktop theme": "Desktopdesign",
    "Desktop background": "Desktophintergrund",
    "Open Rice Creator for wallpaper and themes…": "Rice Creator für Hintergründe und Designs öffnen…",
    "Rice Creator launch requested": "Rice Creator wird gestartet",
    "Rice Creator is not installed. Wallpaper editing is unavailable in this session.":
        "Rice Creator ist nicht installiert. Hintergründe können in dieser Sitzung nicht bearbeitet werden.",
    "Wallpapers belong to Rice recipes. The installed Rice Creator can select bundled backgrounds or import verified private PNGs. Save and activate that recipe to use its wallpaper; this Control Panel does not silently overwrite the running desktop.":
        "Hintergründe gehören zu Rice-Rezepten. Der installierte Rice Creator kann mitgelieferte Hintergründe wählen oder geprüfte private PNGs importieren. Speichern und aktivieren Sie das Rezept, um seinen Hintergrund zu nutzen; diese Systemsteuerung überschreibt den laufenden Desktop nicht stillschweigend.",
    "These preferences affect only the next RiceBowl Wayland login. Other desktop sessions are not modified.":
        "Diese Einstellungen gelten nur für die nächste RiceBowl-Wayland-Anmeldung. Andere Sitzungen bleiben unverändert.",
    "Input changes apply to this RiceBowl session as soon as you press Apply and are kept for future logins. Other desktop sessions are not modified.":
        "Eingabeänderungen gelten in dieser RiceBowl-Sitzung sofort nach „Übernehmen“ und bleiben für spätere Anmeldungen erhalten. Andere Sitzungen bleiben unverändert.",
    "Pointer settings depend on connected device support (touchpad: {}). Keyboard repeat uses labwc's compositor settings.":
        "Zeigereinstellungen hängen von den angeschlossenen Geräten ab (Touchpad: {}). Die Tastaturwiederholung nutzt die Einstellungen von labwc.",
    "Private RiceSpice preferences unavailable: {}": "Private RiceSpice-Einstellungen nicht verfügbar: {}",
    "Currently using inherited settings": "Derzeit werden geerbte Einstellungen verwendet",
    "RiceBowl overrides enabled": "RiceBowl-Einstellungen aktiv",
    "Restore inherited settings": "Geerbte Einstellungen wiederherstellen",
    "Restore inherited settings for next login": "Geerbte Einstellungen für die nächste Anmeldung wiederherstellen",
    "Save for next RiceBowl login": "Für die nächste RiceBowl-Anmeldung speichern",
    "Choose a supported value for each option": "Wählen Sie für jede Option einen unterstützten Wert",
    "Mouse pointer speed": "Zeigergeschwindigkeit (Maus)",
    "Touchpad pointer speed": "Zeigergeschwindigkeit (Touchpad)",
    "TrackPoint pointer speed": "Zeigergeschwindigkeit (TrackPoint)",
    "No TrackPoint is connected right now; this speed cannot be applied.":
        "Derzeit ist kein TrackPoint angeschlossen; diese Geschwindigkeit kann nicht angewendet werden.",
    "Touchpad tap to click": "Touchpad: Tippen zum Klicken",
    "Disable touchpad while typing": "Touchpad beim Tippen deaktivieren",
    "Keyboard repeat delay (ms)": "Verzögerung der Tastaturwiederholung (ms)",
    "Keyboard repeats per second": "Tastaturwiederholungen pro Sekunde",
    "Cursor size (theme dependent)": "Zeigergröße (abhängig vom Design)",
    "Request high-contrast GTK theme": "GTK-Design mit hohem Kontrast anfordern",
    "Start Orca on full RiceBowl login": "Orca bei vollständiger RiceBowl-Anmeldung starten",
    "Orca is ": "Orca ist ",
    "Restore RicePop appearance defaults": "RicePop-Standarddarstellung wiederherstellen",
    # Displays.
    "Active monitors only. A trial resolution or scale is automatically reverted after 18 seconds unless you confirm it. Changes apply only to the current RiceBowl session.":
        "Nur aktive Bildschirme. Eine Probeauflösung oder -skalierung wird nach 18 Sekunden automatisch zurückgenommen, wenn Sie sie nicht bestätigen. Änderungen gelten nur für die aktuelle RiceBowl-Sitzung.",
    "Refresh monitors": "Bildschirme aktualisieren",
    "Open RiceSpice inside the opt-in RiceBowl labwc session to inspect or edit monitors.":
        "Öffnen Sie RiceSpice in der RiceBowl-labwc-Sitzung, um Bildschirme anzuzeigen oder zu ändern.",
    "Open external display editor…": "Externen Anzeigeeditor öffnen…",
    "Choose a supported mode and scale": "Wählen Sie einen unterstützten Modus und eine Skalierung",
    "Try settings on ": "Einstellungen testen auf ",
    "Keep current ({}×)": "Aktuelle beibehalten ({}×)",
    "Keep current ({})": "Aktuelle beibehalten ({})",
    "Effective resolution and display scale": "Effektive Auflösung und Skalierung",
    "Hardware mode and refresh rate": "Hardware-Modus und Bildwiederholrate",
    "This panel advertises one native hardware mode. Choose the effective desktop resolution via scaling above for sharp text.":
        "Dieses Display meldet einen nativen Hardware-Modus. Wählen Sie oben über die Skalierung die gewünschte effektive Desktop-Auflösung für scharfe Schrift.",
    "Orientation": "Ausrichtung",
    "Landscape (0°)": "Querformat (0°)",
    "Rotated 90°": "Um 90° gedreht",
    "Rotated 180°": "Um 180° gedreht",
    "Rotated 270°": "Um 270° gedreht",
    "Arrange side by side": "Nebeneinander anordnen",
    "Arrange stacked": "Übereinander anordnen",
    "Monitors in use": "Verwendete Bildschirme",
    "One monitor always stays on. A change is undone after 18 seconds unless you confirm it.":
        "Ein Bildschirm bleibt immer an. Eine Änderung wird nach 18 Sekunden zurückgenommen, wenn Sie sie nicht bestätigen.",
    "Turn off": "Ausschalten",
    "Turn on": "Einschalten",
    "Use only this one": "Nur diesen verwenden",
    "Main monitor": "Hauptbildschirm",
    "The taskbar menu, the desktop icons and new notifications appear there while it is connected.":
        "Startmenü, Schreibtischsymbole und neue Benachrichtigungen erscheinen dort, solange er angeschlossen ist.",
    "Decide automatically": "Automatisch entscheiden",
    "{} (not connected)": "{} (nicht angeschlossen)",
    "Main monitor changed": "Hauptbildschirm geändert",
    "{} more entries belong to other desktops or are already part of RiceBowl; they do not start here.":
        "{} weitere Einträge gehören zu anderen Desktops oder sind in RiceBowl schon enthalten; sie starten hier nicht.",
    "Startup programs unavailable: {}": "Autostart nicht verfügbar: {}",
    "{} duplicates a RiceBowl session service": "{} ist in RiceBowl schon enthalten",
    "{} only works on X11": "{} funktioniert nur unter X11",
    "not an application": "kein Programm",
    "OnlyShowIn excludes this desktop": "nicht für diesen Desktop gedacht",
    "NotShowIn excludes this desktop": "für diesen Desktop ausgeschlossen",
    "no Exec": "kein Befehl angegeben",
    "unparsable Exec": "Befehl nicht lesbar",
    "TryExec not found": "Programm nicht installiert",
    "needs a terminal (Terminal=true)": "braucht ein Terminal",
    "Programs that start at login": "Programme, die beim Anmelden starten",
    "Startup": "Autostart",
    "Startup program saved": "Autostart gespeichert",
    "Startup program name": "Name des Autostart-Programms",
    "Startup program command": "Befehl des Autostart-Programms",
    "Nothing starts automatically when you log in.":
        "Beim Anmelden startet nichts automatisch.",
    "Will not start": "Startet nicht",
    "Pair {}": "{} koppeln",
    "Yes": "Ja",
    "Pair": "Koppeln",
    "Allow": "Zulassen",
    "PIN or code": "PIN oder Code",
    "Enter the PIN of the device. It is often on the device or in its manual.":
        "Geben Sie die PIN des Geräts ein. Sie steht oft auf dem Gerät oder in der Anleitung.",
    "Enter the number that the device shows.": "Geben Sie die Zahl ein, die das Gerät anzeigt.",
    "Does the device show the same number?": "Zeigt das Gerät dieselbe Zahl?",
    "The device wants to pair with this computer. Allow it?":
        "Das Gerät möchte sich mit diesem Computer koppeln. Zulassen?",
    "Type this number on the device, then press Enter there.":
        "Tippen Sie diese Zahl auf dem Gerät ein und drücken Sie dort die Eingabetaste.",
    "The device did not accept the code; try again":
        "Das Gerät hat den Code nicht angenommen; versuchen Sie es erneut",
    "The device refused to pair": "Das Gerät hat die Kopplung abgelehnt",
    "Pairing was cancelled": "Die Kopplung wurde abgebrochen",
    "Nobody confirmed the pairing in time; try again":
        "Die Kopplung wurde nicht rechtzeitig bestätigt; versuchen Sie es erneut",
    "The device does not answer; put it in pairing mode and try again":
        "Das Gerät antwortet nicht; schalten Sie es in den Kopplungsmodus und versuchen Sie es erneut",
    "Another pairing is still running; try again in a moment":
        "Eine andere Kopplung läuft noch; versuchen Sie es gleich noch einmal",
    "Bluetooth pairing could not be confirmed; refresh":
        "Die Bluetooth-Kopplung konnte nicht bestätigt werden; aktualisieren Sie die Seite",
    "Connect to a hidden network…": "Mit verborgenem Netzwerk verbinden…",
    "Connect to a hidden network": "Mit verborgenem Netzwerk verbinden",
    "Hidden network": "Verborgenes Netzwerk",
    "Network name": "Netzwerkname",
    "Password (empty for an open network)": "Kennwort (leer bei offenem Netzwerk)",
    "Address and DNS…": "Adresse und DNS…",
    "Address and DNS: {}": "Adresse und DNS: {}",
    "Forget…": "Entfernen…",
    "Forget {}? The saved password and settings are removed.":
        "{} entfernen? Das gespeicherte Kennwort und die Einstellungen werden gelöscht.",
    "You will be disconnected.": "Die Verbindung wird getrennt.",
    "Ethernet {}: {}": "Kabelnetzwerk {}: {}",
    "No cable connected": "Kein Kabel angeschlossen",
    "Not managed here": "Wird hier nicht verwaltet",
    "Connecting…": "Verbindung wird hergestellt…",
    "State unknown": "Status unbekannt",
    "IPv4 address": "IPv4-Adresse",
    "IPv6 address": "IPv6-Adresse",
    "IPv6 gateway": "IPv6-Gateway",
    "IPv6 DNS servers": "IPv6-DNS-Server",
    "Close": "Schließen",
    "DNS servers": "DNS-Server",
    "Hardware address": "Hardwareadresse",
    "Speed": "Geschwindigkeit",
    "Address automatic (DHCP)": "Adresse automatisch (DHCP)",
    "Fixed address": "Feste Adresse",
    "Address with prefix": "Adresse mit Präfix",
    "automatic": "automatisch",
    "Not connected; no address in use.": "Nicht verbunden; keine Adresse in Verwendung.",
    "This connection uses settings that only the network editor can change.":
        "Diese Verbindung hat Einstellungen, die nur der Netzwerkeditor ändern kann.",
    "Enter the exact network name (up to 32 characters)":
        "Geben Sie den genauen Netzwerknamen ein (höchstens 32 Zeichen)",
    "The Wi-Fi password must contain 8 to 63 characters":
        "Das WLAN-Kennwort muss 8 bis 63 Zeichen lang sein",
    "Turn Wi-Fi on first": "Schalten Sie zuerst das WLAN ein",
    "Could not join this network; check its name and password":
        "Verbindung nicht möglich; prüfen Sie Netzwerknamen und Kennwort",
    "The saved network could not be removed":
        "Das gespeicherte Netzwerk konnte nicht entfernt werden",
    "Enter DNS servers as addresses, for example 9.9.9.9":
        "Geben Sie DNS-Server als Adressen ein, zum Beispiel 9.9.9.9",
    "Enter up to six different DNS servers": "Geben Sie höchstens sechs verschiedene DNS-Server ein",
    "Enter the address with its prefix, for example 192.168.1.20/24":
        "Geben Sie die Adresse mit Präfix ein, zum Beispiel 192.168.1.20/24",
    "This address cannot be used for a computer":
        "Diese Adresse kann kein Computer verwenden",
    "Enter the gateway as an address, for example 192.168.1.1":
        "Geben Sie das Gateway als Adresse ein, zum Beispiel 192.168.1.1",
    "The gateway must be another address in the same network":
        "Das Gateway muss eine andere Adresse im selben Netz sein",
    "The network did not come up with these settings; the old ones are back":
        "Mit diesen Einstellungen kam keine Verbindung zustande; die alten gelten wieder",
    "The new network settings failed and the old ones could not be restored; check this connection":
        "Die neuen Netzwerkeinstellungen sind fehlgeschlagen und die alten ließen sich nicht wiederherstellen; prüfen Sie diese Verbindung",
    "Unable to load Luna icon {}": "Luna-Symbol {} konnte nicht geladen werden",
    "Desktop wallpaper": "Desktop-Hintergrundbild",
    "Choose a bundled original wallpaper or your own image file. Changes apply immediately to this RiceBowl session and are remembered for future logins.":
        "Wählen Sie ein mitgeliefertes Original-Hintergrundbild oder eine eigene Bilddatei. Änderungen werden sofort in dieser RiceBowl-Sitzung übernommen und für künftige Anmeldungen gemerkt.",
    "Rice default": "Rice-Standard",
    "Rolling Hills": "Sanfte Hügel",
    "Classic Teal": "Klassisch Petrol",
    "Glass Blue": "Glas Blau",
    "Glass Night": "Glas Nacht",
    "Aurora Day": "Aurora Tag",
    "Aurora Night": "Aurora Nacht",
    "Pastel": "Pastell",
    "Green Future": "Grüne Zukunft",
    "Ten Blue": "Ten Blau",
    "Ten Midnight": "Ten Mitternacht",
    "Meridian Day": "Meridian Tag",
    "Meridian Night": "Meridian Nacht",
    "Phantom Crimson": "Phantom Purpur",
    "Wallpaper position": "Ausrichtung des Hintergrundbilds",
    "Fill screen": "Bildschirm füllen",
    "Fit inside screen": "An Bildschirm anpassen",
    "Stretch": "Strecken",
    "Center": "Zentriert",
    "Tile": "Nebeneinander (Kacheln)",
    "Choose wallpaper": "Hintergrund auswählen",
    "Images (PNG, JPEG, WebP)": "Bilder (PNG, JPEG, WebP)",
    "Images, videos and GIFs": "Bilder, Videos und GIFs",
    "A video or GIF plays as a live wallpaper in a loop, without sound. It pauses while the desktop is covered or the screen is off.":
        "Ein Video oder GIF läuft als Live-Hintergrund in Schleife, ohne Ton. Es pausiert, solange der Desktop verdeckt oder der Bildschirm aus ist.",
    "Video wallpapers need ffmpeg. Install the ffmpeg package.":
        "Videohintergründe brauchen ffmpeg. Installiere das Paket ffmpeg.",
    "ffmpeg cannot play this video": "ffmpeg kann dieses Video nicht abspielen",
    "Open": "Öffnen",
    "Browse image…": "Durchsuchen…",
    "Apply wallpaper now": "Hintergrundbild sofort übernehmen",
    "Use rice default": "Rice-Standard verwenden",
    "Wallpaper applied immediately": "Hintergrundbild sofort übernommen",
    "Wallpaper saved for the next RiceBowl login": "Hintergrundbild für die nächste RiceBowl-Anmeldung gespeichert",
    "Date and Time Properties": "Eigenschaften von Datum und Uhrzeit",
    "Date & Time": "Datum und Uhrzeit",
    "Time Zone": "Zeitzone",
    "Date and time": "Datum und Uhrzeit",
    "Themes and Appearance": "Designs und Darstellung",
    "Themes": "Designs",
    "Options": "Optionen",
    "Regional and Language Options": "Regions- und Sprachoptionen",
    "Regional Options": "Regionale Einstellungen",
    "Languages": "Sprachen",
    "Scan for nearby devices (6 s)": "Nach Geräten in der Nähe suchen (6 s)",
    "No known devices. Click Scan to discover nearby Bluetooth devices.":
        "Keine bekannten Geräte. Klicken Sie auf Suchen, um Bluetooth-Geräte in der Nähe zu finden.",
    "paired": "gekoppelt",
    "not paired": "nicht gekoppelt",
    "Pair and connect": "Koppeln und verbinden",
    "Remove": "Entfernen",
    "Night Light": "Nachtlicht",
    "Install wlsunset or gammastep to enable Night Light.":
        "Installieren Sie wlsunset oder gammastep, um das Nachtlicht zu nutzen.",
    "Night Light color temperature": "Farbtemperatur des Nachtlichts",
    "Turn Night Light on": "Nachtlicht einschalten",
    "Turn Night Light off": "Nachtlicht ausschalten",
    "Screenshot tools": "Bildschirmfoto-Werkzeuge",
    "Install grim (and slurp for regions) to take screenshots.":
        "Installieren Sie grim (und slurp für Bereiche), um Bildschirmfotos aufzunehmen.",
    "Full screenshot (Pictures)": "Vollbild-Foto (Bilder)",
    "Region screenshot (Pictures)": "Bereichs-Foto (Bilder)",
    "Full screenshot to clipboard": "Vollbild in Zwischenablage",
    "Screenshot saved: {}": "Bildschirmfoto gespeichert: {}",
    "Screenshot copied to clipboard": "Bildschirmfoto in Zwischenablage kopiert",
    "Safely Remove Hardware": "Hardware sicher entfernen",
    "No removable USB drives are currently connected.":
        "Derzeit sind keine entfernbaren USB-Laufwerke angeschlossen.",
    "Safely eject {}": "{} sicher auswerfen",
    "Rotate screen 90° (tablet)": "Bildschirm um 90° drehen (Tablet)",
    "Reset screen to 0°": "Bildschirm auf 0° zurücksetzen",
    "Keep scale 1 and do not suggest again": "Skalierung 1 behalten und nicht mehr vorschlagen",
    "Keep these display settings": "Diese Anzeigeeinstellungen beibehalten",
    "Monitor settings kept and saved for future logins":
        "Anzeigeeinstellungen beibehalten und für künftige Anmeldungen gespeichert",
    "Open Display & Wallpaper settings…": "Anzeige- & Hintergrundbild-Einstellungen öffnen…",
    "Keep this monitor layout": "Diese Bildschirmanordnung beibehalten",
    "Display trial: {}. {}": "Anzeigetest: {}. {}",
    "Monitor trial started. Confirm before the 18-second timeout.":
        "Bildschirmtest gestartet. Bestätigen Sie vor Ablauf von 18 Sekunden.",
    "Monitor guard unavailable. Await its automatic rollback.":
        "Bildschirmschutz nicht verfügbar. Warten Sie auf die automatische Rücknahme.",
    "Display guard unavailable; wait for its automatic rollback: {}":
        "Anzeigeschutz nicht verfügbar; warten Sie auf die automatische Rücknahme: {}",
    "Confirmation sent. Verifying the display layout…": "Bestätigung gesendet. Bildschirmanordnung wird geprüft…",
    "Confirmation sent; checking the display guard…": "Bestätigung gesendet; Anzeigeschutz wird geprüft…",
    "Could not confirm; automatic rollback remains active: {}":
        "Bestätigung fehlgeschlagen; automatische Rücknahme bleibt aktiv: {}",
    "Cannot confirm: ": "Bestätigung nicht möglich: ",
    "Cannot show the monitor confirmation window": "Bestätigungsfenster kann nicht angezeigt werden",
    "Display confirmation requires a full RiceBowl login":
        "Die Anzeigebestätigung erfordert eine vollständige RiceBowl-Anmeldung",
    "RiceBowl · Confirm monitor layout": "RiceBowl · Bildschirmanordnung bestätigen",
    "Confirm and keep the complete monitor layout": "Gesamte Bildschirmanordnung bestätigen und behalten",
    "Confirm the saved layout within 18 seconds, or it will roll back.":
        "Bestätigen Sie die gespeicherte Anordnung innerhalb von 18 Sekunden, sonst wird sie zurückgenommen.",
    "The saved monitor layout was tried automatically. Keep it within 18 seconds or it will be restored.":
        "Die gespeicherte Bildschirmanordnung wurde automatisch getestet. Behalten Sie sie innerhalb von 18 Sekunden, sonst wird die vorherige wiederhergestellt.",
    "Saved monitor layout": "Gespeicherte Bildschirmanordnung",
    "Saved monitor layout unavailable: {}": "Gespeicherte Bildschirmanordnung nicht verfügbar: {}",
    "No monitor layout has been saved.": "Es wurde keine Bildschirmanordnung gespeichert.",
    "Monitor layout: ": "Bildschirmanordnung: ",
    "Current layout: {}": "Aktuelle Anordnung: {}",
    "Save current layout as preset": "Aktuelle Anordnung als Vorgabe speichern",
    "Forget saved monitor layout": "Gespeicherte Bildschirmanordnung vergessen",
    "Try entire saved monitor layout": "Gesamte gespeicherte Anordnung testen",
    "Try saved layout on ": "Gespeicherte Anordnung testen auf ",
    "Full restore unavailable: ": "Vollständige Wiederherstellung nicht verfügbar: ",
    "Enable next-login monitor trial": "Bildschirmtest bei der nächsten Anmeldung einschalten",
    "Disable next-login monitor trial": "Bildschirmtest bei der nächsten Anmeldung ausschalten",
    "Needs administrator authorization. The running session keeps its layout until you log in again.":
        "Erfordert Administratorrechte. Die laufende Sitzung behält ihre Anordnung bis zur nächsten Anmeldung.",
    "Save the current arrangement as a private preset. At every RiceBowl login it is re-applied before the panel starts when exactly the same monitors are connected; a different set of monitors is left untouched. Trying a layout yourself always needs a guarded trial and confirmation.":
        "Speichert die aktuelle Anordnung als private Vorgabe. Bei jeder RiceBowl-Anmeldung wird sie vor dem Start der Taskleiste angewendet, wenn genau dieselben Bildschirme angeschlossen sind; andere Bildschirme bleiben unberührt. Eigene Tests brauchen immer einen geschützten Probelauf mit Bestätigung.",
    "Optional fallback: if the saved layout cannot be re-applied at login, offer it as a trial to confirm within 18 seconds. Otherwise the original arrangement returns.":
        "Optionaler Ausweg: Wenn die gespeicherte Anordnung beim Anmelden nicht angewendet werden kann, wird sie als Test angeboten, der innerhalb von 18 Sekunden zu bestätigen ist. Sonst kehrt die ursprüngliche Anordnung zurück.",
    # Messages from the shared Control Panel backends.
    "The current user is not in the account database": "Der aktuelle Benutzer steht nicht in der Kontendatenbank",
    "No terminal with passwd is available; run passwd in a terminal":
        "Kein Terminal mit passwd verfügbar; führen Sie passwd in einem Terminal aus",
    "Could not start the terminal": "Das Terminal konnte nicht gestartet werden",
    "No update tool (Update Manager, Software) is installed":
        "Kein Updateprogramm (Aktualisierungsverwaltung, Software) installiert",
    "Could not start the update tool": "Das Updateprogramm konnte nicht gestartet werden",
    "The CUPS print service is not running": "Der CUPS-Druckdienst läuft nicht",
    "Choose a listed printer": "Wählen Sie einen aufgeführten Drucker",
    "That printer is no longer available; refresh": "Dieser Drucker ist nicht mehr verfügbar; aktualisieren",
    "The default printer changed; refresh before applying":
        "Der Standarddrucker wurde geändert; vor dem Übernehmen aktualisieren",
    "Default printer may have changed; verification failed":
        "Der Standarddrucker wurde evtl. geändert; Prüfung fehlgeschlagen",
    "No printer setup tool (system-config-printer) is installed":
        "Kein Druckereinrichtungsprogramm (system-config-printer) installiert",
    "Could not start the printer setup tool": "Das Druckereinrichtungsprogramm konnte nicht gestartet werden",
    "System Locale": "Systemgebietsschema",
    "No keyboard layouts are available": "Keine Tastaturlayouts verfügbar",
    "Choose a listed keyboard layout": "Wählen Sie ein aufgeführtes Tastaturlayout",
    "That keyboard layout is not offered by this system": "Dieses Tastaturlayout wird vom System nicht angeboten",
    "Keyboard layout changed; refresh before applying": "Tastaturlayout geändert; vor dem Übernehmen aktualisieren",
    "Keyboard layout may have changed; verification failed": "Tastaturlayout evtl. geändert; Prüfung fehlgeschlagen",
    "Saved monitor layout changed; refresh before replacing":
        "Gespeicherte Bildschirmanordnung geändert; vor dem Ersetzen aktualisieren",
    "Save a monitor layout before enabling login restoration":
        "Speichern Sie zuerst eine Bildschirmanordnung",
    "Automatic monitor trial setting changed; refresh first":
        "Einstellung des automatischen Bildschirmtests geändert; zuerst aktualisieren",
    "Saved layout does not match the connected enabled monitors":
        "Die gespeicherte Anordnung passt nicht zu den angeschlossenen Bildschirmen",
    "Saved monitor mode is no longer available": "Der gespeicherte Bildschirmmodus ist nicht mehr verfügbar",
    "Saved monitor layout is already active": "Die gespeicherte Bildschirmanordnung ist bereits aktiv",
    "Monitor restore is restricted to the active RiceBowl session":
        "Bildschirmwiederherstellung ist nur in der aktiven RiceBowl-Sitzung möglich",
    "Saved monitor layout changed; refresh before restoring":
        "Gespeicherte Bildschirmanordnung geändert; vor dem Wiederherstellen aktualisieren",
    "Could not start the independent monitor restore guard":
        "Der unabhängige Wiederherstellungsschutz konnte nicht gestartet werden",
    "Another monitor change is pending": "Eine andere Bildschirmänderung steht aus",
    "Monitor topology changed; nothing applied": "Bildschirmkonfiguration geändert; nichts angewendet",
    "Trying all saved monitor settings": "Alle gespeicherten Bildschirmeinstellungen werden getestet",
    "Monitor restore was interrupted": "Die Bildschirmwiederherstellung wurde unterbrochen",
    "Monitor restore could not be verified": "Die Bildschirmwiederherstellung konnte nicht geprüft werden",
    "Full monitor layout does not match the preset": "Die Bildschirmanordnung entspricht nicht der Vorgabe",
    "Confirm the entire layout within 18 seconds": "Bestätigen Sie die gesamte Anordnung innerhalb von 18 Sekunden",
    "Full monitor layout confirmed": "Gesamte Bildschirmanordnung bestätigt",
    "Output refresh rejected": "Aktualisierung der Ausgabe abgelehnt",
    "Layout kept; restart RiceBowl to refresh the panel":
        "Anordnung behalten; RiceBowl neu starten, um die Taskleiste zu aktualisieren",
    "Original full monitor layout could not be verified":
        "Die ursprüngliche Bildschirmanordnung konnte nicht geprüft werden",
    "Cannot verify full rollback: {}": "Vollständige Rücknahme nicht prüfbar: {}",
    "Full original layout restored": "Ursprüngliche Anordnung vollständig wiederhergestellt",
    "Luna settings changed elsewhere; refresh before saving":
        "Luna-Einstellungen wurden anderswo geändert; vor dem Speichern aktualisieren",
    "Taskbar settings changed elsewhere; reload": "Taskleisteneinstellungen wurden anderswo geändert; neu laden",
    "Unsupported Luna clock format": "Nicht unterstütztes Luna-Uhrzeitformat",
    # Backend service errors (settings_backend, audio_devices, keyboard_layout).
    "Not inside a running RiceBowl session": "Nicht innerhalb einer laufenden RiceBowl-Sitzung",
    "Choose a layout code such as de or us": "Wählen Sie ein Tastaturkürzel wie de oder us",
    "That keyboard layout is not offered by this system":
        "Dieses Tastaturlayout wird von diesem System nicht angeboten",
    "This session has no switchable keyboard layout":
        "Diese Sitzung hat kein umschaltbares Tastaturlayout",
    "Cannot read the session keyboard settings":
        "Die Tastatureinstellungen der Sitzung konnten nicht gelesen werden",
    "timedatectl is not installed": "timedatectl ist nicht installiert",
    "System time service is unavailable or timed out":
        "Der Systemzeitdienst ist nicht verfügbar oder hat nicht rechtzeitig geantwortet",
    "System time service denied the request or returned invalid data":
        "Der Systemzeitdienst hat die Anfrage abgelehnt oder ungültige Daten geliefert",
    "System time service returned invalid data":
        "Der Systemzeitdienst hat ungültige Daten geliefert",
    "This system does not offer automatic time synchronization":
        "Dieses System bietet keine automatische Zeitsynchronisierung",
    "Automatic time state changed; refresh before applying":
        "Status der automatischen Uhrzeit geändert; vor dem Übernehmen aktualisieren",
    "Automatic time is enabled; disable it and refresh first":
        "Automatische Uhrzeit ist aktiviert; zuerst deaktivieren und aktualisieren",
    "Choose a supported timezone": "Wählen Sie eine unterstützte Zeitzone",
    "System timezone changed; refresh before applying":
        "Systemzeitzone geändert; vor dem Übernehmen aktualisieren",
    "No supported settings application is installed":
        "Keine unterstützte Einstellungsanwendung ist installiert",
    "Could not start the installed settings application":
        "Die installierte Einstellungsanwendung konnte nicht gestartet werden",
    "NetworkManager nmcli is not installed": "NetworkManager (nmcli) ist nicht installiert",
    "NetworkManager is unavailable or timed out":
        "NetworkManager ist nicht verfügbar oder hat nicht rechtzeitig geantwortet",
    "NetworkManager denied the request or returned invalid data":
        "NetworkManager hat die Anfrage abgelehnt oder ungültige Daten geliefert",
    "NetworkManager returned invalid radio state":
        "NetworkManager hat einen ungültigen Funkstatus geliefert",
    "pactl is not installed": "pactl ist nicht installiert",
    "Audio server is unreachable or timed out":
        "Der Audiodienst ist nicht erreichbar oder hat nicht rechtzeitig geantwortet",
    "Audio server rejected the requested operation":
        "Der Audiodienst hat den angeforderten Vorgang abgelehnt",
    "Default audio device is unavailable": "Das Standard-Audiogerät ist nicht verfügbar",
    "Selected audio device is not available": "Das ausgewählte Audiogerät ist nicht verfügbar",
    "Default audio device changed since review":
        "Das Standard-Audiogerät wurde seit dem Laden geändert",
    "Keyboard shortcuts": "Tastenkürzel",
    "Input method for typing other scripts": "Eingabemethode für andere Schriften",
    "Input method": "Eingabemethode",
    "Automatic (only what you start at login)": "Automatisch (nur, was Sie beim Anmelden starten)",
    "None": "Keine",
    "Save input method": "Eingabemethode speichern",
    "Select an input method first": "Wählen Sie zuerst eine Eingabemethode aus",
    "Input method saved; applies at next login":
        "Eingabemethode gespeichert; gilt ab der nächsten Anmeldung",
    "No input-method program (fcitx5 or IBus) is installed, so programs are not told "
    "about one. Install fcitx5 or ibus to type Chinese, Japanese or Korean.":
        "Es ist kein Eingabemethodenprogramm (fcitx5 oder IBus) installiert, daher wird "
        "Programmen keines gemeldet. Installieren Sie fcitx5 oder ibus, um Chinesisch, "
        "Japanisch oder Koreanisch zu schreiben.",
    "Applies at the next login. The chosen program is started with the session unless "
    "you already start it from Startup applications.":
        "Gilt ab der nächsten Anmeldung. Das gewählte Programm wird mit der Sitzung "
        "gestartet, sofern Sie es nicht schon über die Autostart-Programme starten.",
    "View, customize or disable session keybinds":
        "Tastenkürzel der Sitzung anzeigen, anpassen oder deaktivieren",
    "Filter programs...": "Programme filtern...",
    "Filter programs": "Programme filtern",
    "Choose which installed program opens web links, e-mail, folders and the terminal. Recommended programs appear first, followed by all other installed applications. Saved to ~/.config/mimeapps.list; other entries stay.":
        "Wählen Sie, welches installierte Programm Weblinks, E-Mails, Ordner und das Terminal öffnet. Empfohlene Programme stehen oben, darunter alle übrigen installierten Programme. Gespeichert in ~/.config/mimeapps.list; andere Einträge bleiben erhalten.",
    "Customize session keyboard shortcuts using labwc key syntax (modifiers C=Ctrl, A=Alt, S=Shift, W=Super, e.g. W-e or Super_L; leave empty to disable). Saved to ~/.config/ricebowl/hotkeys.json and applied live without touching ~/.config/labwc.":
        "Passen Sie die Tastenkürzel der Sitzung in labwc-Syntax an (Modifikatoren C=Strg, A=Alt, S=Umschalt, W=Super, z. B. W-e oder Super_L; leer lassen zum Deaktivieren). Gespeichert in ~/.config/ricebowl/hotkeys.json und direkt aktiv, ohne ~/.config/labwc zu verändern.",
    "Reset": "Zurücksetzen",
    "Disable": "Deaktivieren",
    "Save and apply shortcuts": "Tastenkürzel speichern und übernehmen",
    "Reset all to defaults": "Alle auf Standard zurücksetzen",
    "Keyboard shortcuts saved and applied to running labwc.":
        "Tastenkürzel gespeichert und in labwc übernommen.",
    "Keyboard shortcuts saved to ~/.config/ricebowl/hotkeys.json.":
        "Tastenkürzel in ~/.config/ricebowl/hotkeys.json gespeichert.",
    # Luna lock screen (lock_scene.py draws these into the backdrop; swaylock's
    # own ring words "Wrong", "Verifying" and "Caps Lock" are fixed English).
    "Computer locked": "Computer gesperrt",
    "Type your password and press Enter.": "Kennwort eingeben und Eingabetaste drücken.",
    "Your programs are still running.": "Ihre Programme laufen weiter.",
    "Enter unlocks, Esc clears what you typed. A wrong password and Caps Lock are shown in the ring.":
        "Eingabetaste entsperrt, Esc löscht die Eingabe. Falsches Kennwort und Feststelltaste zeigt der Ring.",
    "User": "Benutzer",
    "Screen not locked": "Bildschirm nicht gesperrt",
    "swaylock is unavailable; screen not locked":
        "swaylock ist nicht verfügbar; der Bildschirm wurde nicht gesperrt",
    "swaylock failed; screen lock not confirmed":
        "swaylock ist fehlgeschlagen; die Sperre wurde nicht bestätigt",
    "Screen locking is available only in a full RiceBowl Wayland session":
        "Das Sperren ist nur in einer vollständigen RiceBowl-Wayland-Sitzung möglich",
    # P2-6 second pass: the remaining pages as property sheets (6 December 2026).
    "Network Connections": "Netzwerkverbindungen",
    "Wireless": "Drahtlos",
    "Connections": "Verbindungen",
    "Wi-Fi radio": "WLAN-Funk",
    "Advanced network tools": "Erweiterte Netzwerkwerkzeuge",
    "Bluetooth Devices Properties": "Eigenschaften von Bluetooth-Geräte",
    "Devices": "Geräte",
    "Bluetooth adapter": "Bluetooth-Adapter",
    "Notification Properties": "Eigenschaften von Benachrichtigungen",
    "General": "Allgemein",
    "Appearance": "Darstellung",
    "Notification service": "Benachrichtigungsdienst",
    "User Account Properties": "Eigenschaften von Benutzerkonto",
    "Account": "Konto",
    "Password": "Kennwort",
    "Automatic Updates Properties": "Eigenschaften von Automatische Updates",
    "Install": "Installieren",
    "Install updates": "Updates installieren",
    "Printers and Faxes Properties": "Eigenschaften von Drucker und Faxgeräte",
    "Printers": "Drucker",
    "Hardware": "Hardware",
    "Default Programs Properties": "Eigenschaften von Standardprogramme",
    "Web and e-mail": "Web und E-Mail",
    "Files and terminal": "Dateien und Terminal",
    "Keyboard Shortcuts Properties": "Eigenschaften von Tastenkombinationen",
    "Shortcuts": "Tastenkombinationen",
    "About shortcut syntax": "Schreibweise der Tastenkombinationen",
    "Session shortcuts": "Tastenkombinationen der Sitzung",
    "Help and Support Center": "Hilfe- und Supportcenter",
    "Tools and settings": "Werkzeuge und Einstellungen",
    "Taskbar and Start Menu Properties": "Eigenschaften von Taskleiste und Startmenü",
    "Taskbar": "Taskleiste",
    "Related": "Verwandte",
    "Screen reader": "Bildschirmleser",
    "GTK text scale (GTK apps only)": "GTK-Textgröße (nur GTK-Programme)",
    # German-frame leaks found by rendering every Control Panel page in German.
    "Add PEAP/TTLS Wi-Fi only with the server domain supplied by your administrator. "
    "The system CA store or a chosen CA file must verify the server. Passwords are not "
    "saved by RiceSpice.":
        "Fügen Sie ein PEAP/TTLS-WLAN nur mit der Serverdomäne hinzu, die Ihr Administrator "
        "angegeben hat. Der Server muss durch den CA-Speicher des Systems oder eine gewählte "
        "CA-Datei überprüft werden. Kennwörter werden von RiceSpice nicht gespeichert.",
    "Import OpenVPN / WireGuard profile…": "OpenVPN-/WireGuard-Profil importieren…",
    "Advanced certificate/VPN settings (NetworkManager)…":
        "Erweiterte Zertifikat-/VPN-Einstellungen (NetworkManager)…",
    "connected": "verbunden",
    "disconnected": "getrennt",
    "enabled": "aktiviert",
    "Cursor themes can ignore requested sizes. Text scaling uses GDK_DPI_SCALE and does not "
    "scale Qt, Electron or the native RicePlate panel. Screen readers and magnification "
    "still require dedicated assistive tools.":
        "Zeigerdesigns können die gewünschte Größe ignorieren. Die Textskalierung nutzt "
        "GDK_DPI_SCALE und skaliert weder Qt, Electron noch die native RicePlate-Leiste. "
        "Bildschirmleser und Vergrößerung erfordern weiterhin eigene Hilfsprogramme.",
    "Orca is installed. When enabled, RiceBowl starts it only in a full, non-nested login "
    "session. Native RicePlate still needs an accessibility bridge and physical AT testing.":
        "Orca ist installiert. Wenn eingeschaltet, startet RiceBowl es nur in einer "
        "vollständigen Anmeldesitzung (nicht verschachtelt). Die native RicePlate-Leiste "
        "braucht noch eine Zugänglichkeitsbrücke und Tests mit echten Hilfsmitteln.",
    "Orca is not installed. When enabled, RiceBowl starts it only in a full, non-nested "
    "login session. Native RicePlate still needs an accessibility bridge and physical AT "
    "testing.":
        "Orca ist nicht installiert. Wenn eingeschaltet, startet RiceBowl es nur in einer "
        "vollständigen Anmeldesitzung (nicht verschachtelt). Die native RicePlate-Leiste "
        "braucht noch eine Zugänglichkeitsbrücke und Tests mit echten Hilfsmitteln.",
    "Opens {} running passwd. Type the password into that prompt; RiceBowl never sees it.":
        "Öffnet {} mit passwd. Geben Sie das Kennwort in dieser Eingabeaufforderung ein; "
        "RiceBowl sieht es nie.",
    "{} update(s) pending": "{} Update(s) ausstehend",
    "web browser": "Webbrowser",
    "e-mail": "E-Mail",
    "file manager": "Dateimanager",
    "terminal": "Terminal",
    "next Luna login": "bei der nächsten Luna-Anmeldung",
    "console keymap": "Konsolen-Tastaturbelegung",
    "(unset)": "(nicht gesetzt)",
    "unset": "nicht gesetzt",
    "n/a": "n. v.",
    "This session: programs are not told about an input method.":
        "Diese Sitzung: Programmen wird keine Eingabemethode gemeldet.",
    "no RiceBowl rice (not in a RiceBowl Wayland session)":
        "kein RiceBowl-Rice (nicht in einer RiceBowl-Wayland-Sitzung)",
    "(running)": "(läuft)",
    " (default, nothing saved yet)": " (Standard, noch nichts gespeichert)",
    "(not installed)": "(nicht installiert)",
    # Keyboard shortcut names (luna_hotkeys.CONFIGURABLE_HOTKEYS)
    "Search": "Suchen",
    "For EAP-TLS/client certificates and advanced VPN protocols, install NetworkManager's "
    "connection editor.":
        "Für EAP-TLS/Clientzertifikate und erweiterte VPN-Protokolle den Verbindungseditor von "
        "NetworkManager installieren.",
    "…and {} more": "…und {} weitere",
    "Open Start Menu": "Startmenü öffnen",
    "Open Start Menu (Super)": "Startmenü öffnen (Super-Taste)",
    "Show Desktop": "Desktop anzeigen",
    "Open Explorer / Files": "Dateimanager öffnen",
    "Run Dialog": "Dialog „Ausführen“",
    "Lock Screen": "Bildschirm sperren",
    "Open Terminal": "Terminal öffnen",
    "App Launcher": "Programmstarter",
    "Minimize All Windows": "Alle Fenster minimieren",
    "Restore Minimized Windows": "Minimierte Fenster wiederherstellen",
    "Screenshot (Screen)": "Bildschirmfoto (Bildschirm)",
    "Screenshot (Window)": "Bildschirmfoto (Fenster)",
    "Switch Keyboard Layout": "Tastaturlayout wechseln",
    "Task Manager": "Task-Manager",
    "Super + arrow puts a window into one half of the screen. A second arrow takes it into "
    "the corner: first up, then left.":
        "Super + Pfeil setzt ein Fenster in eine Hälfte des Bildschirms. Ein zweiter Pfeil bringt es in die Ecke: erst hoch, dann links.",
    "Snap Window to Left Half": "Fenster an die linke Hälfte andocken",
    "Snap Window to Right Half": "Fenster an die rechte Hälfte andocken",
    "Snap Window to Top Half": "Fenster an die obere Hälfte andocken",
    "Snap Window to Bottom Half": "Fenster an die untere Hälfte andocken",
    # Meridian M8-3 System Settings & M8-4 Lock Screen
    "System Settings": "Systemeinstellungen",
    "Wi-Fi": "WLAN",
    "Wireless radio and nearby networks": "WLAN-Funk und Netzwerke in der Nähe",
    "Adapter power and paired devices": "Adapterstatus und gekoppelte Geräte",
    "Wired and wireless connectivity": "Kabelgebundene und drahtlose Verbindungen",
    "Notification banners and Do Not Disturb": "Mitteilungsbanner und Nicht stören",
    "Output volume, mute, and audio devices": "Lautstärke, Stummschaltung und Audiogeräte",
    "Focus": "Fokus",
    "Do Not Disturb and notification silencing": "Nicht stören und stumme Mitteilungen",
    "Monitors, scaling, and arrangement": "Bildschirme, Skalierung und Anordnung",
    "Wallpaper": "Hintergrundbild",
    "Light/Dark appearance and desktop wallpaper": "Hell-/Dunkelmodus und Schreibtischhintergrund",
    "Desktop & Screen Saver": "Schreibtisch & Bildschirmschoner",
    'On: this computer can be found and connect to devices': 'An: Dieser Computer kann gefunden werden und sich mit Geräten verbinden',
    'Bluetooth is off': 'Bluetooth ist aus',
    'Turn Bluetooth on to see and connect devices.': 'Schalte Bluetooth ein, um Geräte zu sehen und zu verbinden.',
    'Scan (6 s)': 'Suchen (6 s)',
    'Nearby devices': 'Geräte in der Nähe',
    'Searches for devices that are in pairing mode.': 'Sucht nach Geräten im Kopplungsmodus.',
    'No devices': 'Keine Geräte',
    'Put a device in pairing mode, then scan.': 'Versetze ein Gerät in den Kopplungsmodus und suche dann.',
    'Not connected': 'Nicht verbunden',
    'Not paired': 'Nicht gekoppelt',
    'Printing is unavailable': 'Drucken ist nicht verfügbar',
    '. Start the CUPS print service (cups.service) to see and add printers.': '. Starte den CUPS-Druckdienst (cups.service), um Drucker zu sehen und hinzuzufügen.',
    'Print queues and the default printer': 'Druckerwarteschlangen und Standarddrucker',
    'No printers': 'Keine Drucker',
    'No print queue is set up yet. Use Add Printer to find one.': 'Es ist noch keine Druckerwarteschlange eingerichtet. Mit „Drucker hinzufügen“ kannst du einen suchen.',
    'Idle': 'Bereit',
    'Ready': 'Bereit',
    'Printing': 'Druckt',
    'Disabled': 'Deaktiviert',
    'Add Printer': 'Drucker hinzufügen',
    'Add Printer…': 'Drucker hinzufügen…',
    'No printer setup tool (system-config-printer) is installed, so printers cannot be added from here.': 'Es ist kein Drucker-Einrichtungswerkzeug (system-config-printer) installiert, daher können hier keine Drucker hinzugefügt werden.',
    'Opens the system printer setup, which finds network printers and installs drivers.': 'Öffnet die System-Druckereinrichtung, die Netzwerkdrucker findet und Treiber installiert.',
    '{} launch requested': '{} wird gestartet',
    'Profile': 'Profil',
    'Login Items': 'Anmeldeobjekte',
    'These programs start when you log in to the RiceBowl desktop. Switching one off writes a private override; system files are never edited.': 'Diese Programme starten bei der Anmeldung am RiceBowl-Desktop. Beim Ausschalten wird eine private Überschreibung angelegt; Systemdateien werden nie geändert.',
    'Change Picture…': 'Bild ändern…',
    'Remove Picture': 'Bild entfernen',
    'Open your profile': 'Dein Profil öffnen',
    'Choose a picture': 'Bild auswählen',
    'Shown on the lock screen. The login screen keeps its own picture.': 'Wird auf dem Sperrbildschirm angezeigt. Der Anmeldebildschirm behält sein eigenes Bild.',
    'User name': 'Benutzername',
    'Groups': 'Gruppen',
    'Change Password…': 'Passwort ändern…',
    'Opens a terminal running passwd. RiceBowl never sees the password.': 'Öffnet ein Terminal mit passwd. RiceBowl sieht das Passwort nie.',
    'Login Items unavailable: {}': 'Anmeldeobjekte nicht verfügbar: {}',
    'No login items': 'Keine Anmeldeobjekte',
    'Nothing starts automatically when you log in.': 'Beim Anmelden startet nichts automatisch.',
    'Login item saved': 'Anmeldeobjekt gespeichert',
    'Will not start': 'Startet nicht',
    'Login item name': 'Name des Anmeldeobjekts',
    'Login item command': 'Befehl des Anmeldeobjekts',
    'Add': 'Hinzufügen',
    'Not a valid login item': 'Kein gültiges Anmeldeobjekt',
    'That login item no longer exists': 'Dieses Anmeldeobjekt existiert nicht mehr',
    'The login item file is too large': 'Die Datei des Anmeldeobjekts ist zu groß',
    'Could not read the login item: {}': 'Anmeldeobjekt konnte nicht gelesen werden: {}',
    'The login item file is not a desktop entry': 'Die Datei ist kein Desktop-Eintrag',
    'Could not save the login item: {}': 'Anmeldeobjekt konnte nicht gespeichert werden: {}',
    'Enter a name': 'Gib einen Namen ein',
    'Enter a command that can be started directly': 'Gib einen Befehl ein, der direkt gestartet werden kann',
    'Only items added here can be removed; switch others off instead': 'Nur hier hinzugefügte Objekte lassen sich entfernen; schalte andere stattdessen aus',
    'Could not remove the login item: {}': 'Anmeldeobjekt konnte nicht entfernt werden: {}',
    'Your home folder is not known': 'Dein Home-Ordner ist unbekannt',
    'Choose an image file': 'Wähle eine Bilddatei',
    'That image is larger than 24 MB': 'Das Bild ist größer als 24 MB',
    'That image is too small': 'Das Bild ist zu klein',
    'That file is not a usable PNG, JPEG or WebP image': 'Diese Datei ist kein brauchbares PNG-, JPEG- oder WebP-Bild',
    '~/.face is a link; remove it first': '~/.face ist ein Link; entferne ihn zuerst',
    'Could not save the picture: {}': 'Bild konnte nicht gespeichert werden: {}',
    'Could not remove the picture: {}': 'Bild konnte nicht entfernt werden: {}',
    'Accent colour': 'Akzentfarbe',
    'Accent colour saved': 'Akzentfarbe gespeichert',
    'Window buttons': 'Fensterknöpfe',
    'Window buttons saved': 'Fensterknöpfe gespeichert',
    'Window buttons must be left or right': 'Fensterknöpfe müssen links oder rechts sein',
    'Places close, minimize and maximize buttons on the left or right across windows, GTK/Electron apps and Waterfox/Firefox (restart open browser windows to apply).': 'Platziert Schließen-, Minimieren- und Maximieren-Knöpfe links oder rechts in Fenstern, GTK-/Electron-Apps und Waterfox/Firefox (offene Browserfenster zum Übernehmen neu starten).',
    'Places buttons on the left or right in GTK/Electron apps and Waterfox/Firefox (restart open browser windows). Server-side window titlebars stay on the right under labwc 0.7.x (left requires labwc 0.8+).': 'Platziert Knöpfe links oder rechts in GTK-/Electron-Apps und Waterfox/Firefox (offene Browserfenster neu starten). Serverseitige Titelleisten bleiben unter labwc 0.7.x rechts (links benötigt labwc 0.8+).',
    'Reduce motion': 'Bewegung reduzieren',
    'Unknown appearance switch: {}': 'Unbekannter Schalter: {}',
    'Reduce transparency': 'Transparenz reduzieren',
    'Appearance switch saved': 'Schalter gespeichert',
    'Menus, the Dock and Launchpad change at once instead of animating. Applies immediately to the desktop shell; windows are moved by the compositor, which RiceBowl does not animate.': 'Menüs, Dock und Launchpad wechseln sofort, ohne Animation. Gilt sofort für die Desktop-Shell; Fenster bewegt der Compositor, den RiceBowl nicht animiert.',
    'Menu bar, Dock, menus and panels use solid colours instead of the tinted wallpaper. This is a pre-tinted look, not live blur, and windows behind a panel are never blurred.': 'Menüleiste, Dock, Menüs und Panels nutzen einfarbige Flächen statt des getönten Hintergrundbilds. Das ist ein vorgetönter Look, keine Live-Unschärfe; Fenster hinter einem Panel werden nie weichgezeichnet.',
    'Applies at once to the menu bar, Dock, menus and panels of the desktop shell; this window follows the next time it opens. GTK and Qt apps keep their own blue accent: they are themed by their own toolkit.': 'Gilt sofort für Menüleiste, Dock, Menüs und Panels der Desktop-Shell; dieses Fenster folgt beim nächsten Öffnen. GTK- und Qt-Apps behalten ihre eigene blaue Akzentfarbe: Sie werden vom jeweiligen Toolkit gestaltet.',
    'Blue': 'Blau',
    'Purple': 'Violett',
    'Pink': 'Rosa',
    'Red': 'Rot',
    'Orange': 'Orange',
    'Yellow': 'Gelb',
    'Green': 'Grün',
    'Graphite': 'Graphit',
    'Accent must be a #rrggbb colour': 'Akzentfarbe muss eine #rrggbb-Farbe sein',
    'Power Mode': 'Energiemodus',
    'This computer runs on mains power only, or the system does not report a battery.': 'Dieser Computer läuft nur am Netz, oder das System meldet keinen Akku.',
    'Battery level': 'Akkustand',
    'Usage history is not recorded, so no graph is shown.': 'Der Verlauf wird nicht aufgezeichnet, daher gibt es keine Grafik.',
    'No supported power-profile service is available.': 'Es ist kein unterstützter Energieprofil-Dienst verfügbar.',
    'Lock the current desktop': 'Aktuellen Schreibtisch sperren',
    'Sleep…': 'Ruhezustand…',
    'Put the computer to sleep': 'Computer in den Ruhezustand versetzen',
    "Custom Shortcuts": "Eigene Tastenkürzel",
    "Add a key combination that starts a program, for example W-e and \"foot\". Keys use the labwc syntax (C=Ctrl, A=Alt, S=Shift, W=Super). The command is started directly, without shell syntax such as pipes. Keys this rice already uses are refused.": "Füge eine Tastenkombination hinzu, die ein Programm startet, zum Beispiel W-e und \"foot\". Tasten verwenden die labwc-Schreibweise (C=Strg, A=Alt, S=Umschalt, W=Super). Der Befehl wird direkt gestartet, ohne Shell-Syntax wie Pipes. Tasten, die dieser Rice schon verwendet, werden abgelehnt.",
    "Key, e.g. W-e": "Taste, z. B. W-e",
    "Command, e.g. foot": "Befehl, z. B. foot",
    "Shortcut key": "Kürzeltaste",
    "Shortcut command": "Kürzelbefehl",
    "Add Shortcut": "Kürzel hinzufügen",
    "Apply custom shortcuts": "Eigene Kürzel anwenden",
    "Custom shortcuts saved and applied": "Eigene Kürzel gespeichert und angewendet",
    "Custom shortcuts unavailable: {}": "Eigene Kürzel nicht verfügbar: {}",
    "Custom shortcut must be a key and a command": "Ein eigenes Kürzel braucht Taste und Befehl",
    "{} is already used by {}": "{} wird bereits von {} verwendet",
    "{} is used twice": "{} wird doppelt verwendet",
    "Invalid command for {}": "Ungültiger Befehl für {}",
    "At most {} custom shortcuts are supported": "Höchstens {} eigene Kürzel werden unterstützt",
    "Unsupported hot-corner dwell time: {}": "Nicht unterstützte Verzögerung der aktiven Ecke: {}",
    'Immediately': 'Sofort',
    'Short (0.15 s)': 'Kurz (0,15 s)',
    'Medium (0.4 s)': 'Mittel (0,4 s)',
    'Long (1 s)': 'Lang (1 s)',
    'Hot Corner delay': 'Verzögerung der aktiven Ecke',
    'Delay': 'Verzögerung',
    'Hot Corner saved': 'Aktive Ecke gespeichert',
    'Hot Corner delay saved': 'Verzögerung gespeichert',
    'How long the pointer must rest in the corner. A delay avoids accidental triggers. Holding a modifier key is not available: the shell cannot read the keyboard from a screen corner.': 'Wie lange der Zeiger in der Ecke ruhen muss. Eine Verzögerung vermeidet versehentliches Auslösen. Eine Zusatztaste zu halten ist nicht möglich: Die Shell kann die Tastatur in einer Bildschirmecke nicht lesen.',
    "Alert sound and alert volume": "Hinweiston und Hinweislautstärke",
    "Not available yet: RiceBowl does not ship system sounds, so there is nothing to play or set here. The output volume above is real.": "Noch nicht verfügbar: RiceBowl liefert keine Systemklänge mit, daher gibt es hier nichts abzuspielen oder einzustellen. Die Ausgabelautstärke oben ist echt.",
    "Input level": "Eingangspegel",
    "Microphone input level": "Mikrofon-Eingangspegel",
    "The microphone is only listened to while this tab is open and the meter runs. Nothing is recorded or saved.": "Das Mikrofon wird nur abgehört, solange dieser Tab offen ist und die Anzeige läuft. Nichts wird aufgenommen oder gespeichert.",
    "Time format": "Zeitformat",
    "Shown in the menu bar clock and applied as soon as you choose it. The first day of the week is not configurable yet.": "Wird in der Uhr der Menüleiste angezeigt und sofort übernommen. Der erste Tag der Woche ist noch nicht einstellbar.",
    "Back to all preferences": "Zurück zu allen Einstellungen",
    "Show All preferences": "Alle Einstellungen anzeigen",
    "Show All": "Alle einblenden",
    "Light and dark variants that switch with the appearance are not available yet. Pick the matching wallpaper by hand.": "Helle und dunkle Varianten, die mit dem Erscheinungsbild wechseln, gibt es noch nicht. Wähle den passenden Hintergrund von Hand.",
    "Sound Effects": "Soundeffekte",
    "Alert volume": "Hinweiston-Lautstärke",
    "Clipboard History": "Zwischenablage-Verlauf",
    "Clipboard history unavailable": "Zwischenablage-Verlauf nicht verfügbar",
    "Install wl-clipboard (wl-paste and wl-copy) to keep a clipboard history.":
        "wl-clipboard (wl-paste und wl-copy) installieren, um einen Zwischenablage-Verlauf zu führen.",
    "Keep clipboard history": "Zwischenablage-Verlauf führen",
    "Emoji & Symbols": "Emoji & Symbole",
    "Search emoji by English name": "Emoji nach englischem Namen suchen",
    "Search emoji": "Emoji suchen",
    "Skin tone": "Hautfarbe",
    "Default": "Standard",
    "Medium-light": "Mittelhell",
    "Medium-dark": "Mitteldunkel",
    "Recent": "Zuletzt benutzt",
    "Smileys & People": "Smileys & Personen",
    "Animals & Nature": "Tiere & Natur",
    "Food & Drink": "Essen & Trinken",
    "Activities": "Aktivitäten",
    "Travel & Places": "Reisen & Orte",
    "Objects": "Objekte",
    "Symbols": "Symbole",
    "No emoji match this search.": "Kein Emoji passt zu dieser Suche.",
    "Nothing used yet. Pick a category.": "Noch nichts benutzt. Wähle eine Kategorie.",
    "Copied to the clipboard. Paste it with Ctrl+V (typing needs wtype).":
        "In die Zwischenablage kopiert. Mit Strg+V einfügen (Tippen braucht wtype).",
    "Not a known emoji": "Kein bekanntes Emoji",
    "Install wl-clipboard (wl-copy) to insert emoji.":
        "wl-clipboard (wl-copy) installieren, um Emoji einzufügen.",
    "Could not put the emoji on the clipboard.":
        "Das Emoji konnte nicht in die Zwischenablage gelegt werden.",
    "The emoji picker requires GTK 3 and PyGObject": "Die Emoji-Auswahl braucht GTK 3 und PyGObject",
    "The emoji picker requires a graphical Wayland display":
        "Die Emoji-Auswahl braucht eine grafische Wayland-Anzeige",
    "de emoji takes no options": "de emoji nimmt keine Optionen",
    "Share nearby": "In der Nähe teilen",
    "LocalSend is not installed": "LocalSend ist nicht installiert",
    "LocalSend is not installed.": "LocalSend ist nicht installiert.",
    "Install LocalSend (https://localsend.org) to share with nearby devices, for example with: flatpak install flathub org.localsend.localsend_app":
        "Installiere LocalSend (https://localsend.org), um mit Geräten in der Nähe zu teilen, zum Beispiel mit: flatpak install flathub org.localsend.localsend_app",
    "Open LocalSend": "LocalSend öffnen",
    "LocalSend opened": "LocalSend geöffnet",
    "Share with nearby devices": "Mit Geräten in der Nähe teilen",
    "Uses LocalSend, an open tool: RiceBowl adds no network protocol. The other device shows its own accept prompt before anything arrives, unless its owner turned on quick save there.":
        "Nutzt LocalSend, ein offenes Werkzeug: RiceBowl fügt kein Netzwerkprotokoll hinzu. Das andere Gerät fragt selbst nach, bevor etwas ankommt, außer sein Besitzer hat dort Schnellspeichern eingeschaltet.",
    "Only existing regular files can be shared": "Nur vorhandene normale Dateien können geteilt werden",
    "Too many files to share at once": "Zu viele Dateien auf einmal",
    "LocalSend could not be started.": "LocalSend konnte nicht gestartet werden.",
    "left thumb": "linker Daumen",
    "left index finger": "linker Zeigefinger",
    "left middle finger": "linker Mittelfinger",
    "left ring finger": "linker Ringfinger",
    "left little finger": "linker kleiner Finger",
    "right thumb": "rechter Daumen",
    "right index finger": "rechter Zeigefinger",
    "right middle finger": "rechter Mittelfinger",
    "right ring finger": "rechter Ringfinger",
    "right little finger": "rechter kleiner Finger",
    "Fingerprint": "Fingerabdruck",
    "Fingerprints for unlocking, if your computer has a reader": "Fingerabdrücke zum Entsperren, falls dein Computer einen Leser hat",
    "fprintd is not installed.": "fprintd ist nicht installiert.",
    "fprintd did not answer.": "fprintd hat nicht geantwortet.",
    "No fingerprint reader was found.": "Es wurde kein Fingerabdruckleser gefunden.",
    "Fingerprint added.": "Fingerabdruck hinzugefügt.",
    "The fingerprint could not be added.": "Der Fingerabdruck konnte nicht hinzugefügt werden.",
    "The reader cannot store more fingerprints.": "Der Leser kann keine weiteren Fingerabdrücke speichern.",
    "The fingerprint reader reported an error.": "Der Fingerabdruckleser hat einen Fehler gemeldet.",
    "The fingerprint reader was disconnected.": "Der Fingerabdruckleser wurde getrennt.",
    "Good. Lift your finger and touch the reader again.": "Gut. Hebe den Finger an und berühre den Leser erneut.",
    "Scan failed. Try again.": "Scan fehlgeschlagen. Versuche es erneut.",
    "The swipe was too short. Try again.": "Die Wischbewegung war zu kurz. Versuche es erneut.",
    "Centre your finger on the reader and try again.": "Lege den Finger mittig auf den Leser und versuche es erneut.",
    "Lift your finger and try again.": "Hebe den Finger an und versuche es erneut.",
    "The fingerprint reader reported an unknown state.": "Der Fingerabdruckleser hat einen unbekannten Zustand gemeldet.",
    "Enrolment took too long and was stopped.": "Das Hinzufügen dauerte zu lange und wurde abgebrochen.",
    "The fingerprints could not be removed.": "Die Fingerabdrücke konnten nicht entfernt werden.",
    "Not a known finger": "Kein bekannter Finger",
    "Install fprintd using your system package manager (e.g. apt, pacman, or dnf) to use a fingerprint reader.": "Installieren Sie fprintd über Ihren Paketmanager (z. B. apt, pacman oder dnf), um einen Fingerabdruckleser zu nutzen.",
    "This computer has no fingerprint reader that fprintd supports, or its driver is missing. Signing in with your password is unchanged.": "Dieser Computer hat keinen von fprintd unterstützten Fingerabdruckleser, oder der Treiber fehlt. Die Anmeldung mit dem Passwort bleibt unverändert.",
    "The fingerprint service did not answer. Signing in with your password is unchanged.": "Der Fingerabdruck-Dienst hat nicht geantwortet. Die Anmeldung mit dem Passwort bleibt unverändert.",
    "Fingerprint reader": "Fingerabdruckleser",
    "Detected through fprintd.": "Über fprintd erkannt.",
    "Enrolled fingers": "Hinterlegte Finger",
    "None added yet": "Noch keiner hinzugefügt",
    "Add fingerprint": "Fingerabdruck hinzufügen",
    "Add a fingerprint": "Fingerabdruck hinzufügen",
    "Touch the reader repeatedly when asked. Nothing is stored by RiceBowl: fprintd keeps the data.": "Berühre den Leser mehrmals, wenn du dazu aufgefordert wirst. RiceBowl speichert nichts: fprintd verwaltet die Daten.",
    "Remove all fingerprints": "Alle Fingerabdrücke entfernen",
    "Remove fingerprints": "Fingerabdrücke entfernen",
    "Remove all fingerprints?": "Alle Fingerabdrücke entfernen?",
    "This deletes every fingerprint saved for your account on this computer. You can add them again later.": "Das löscht jeden für dein Konto auf diesem Computer gespeicherten Fingerabdruck. Du kannst sie später wieder hinzufügen.",
    "Remove": "Entfernen",
    "Fingerprints removed.": "Fingerabdrücke entfernt.",
    "Use for unlocking": "Zum Entsperren verwenden",
    "Unlocking with a fingerprint is a separate, opt-in system step": "Entsperren mit Fingerabdruck ist ein eigener, freiwilliger Systemschritt",
    "Enrolling does not change how you sign in. To let the lock screen and login accept a fingerprint as well, an administrator runs: sudo /usr/lib/ricebowl-wayland/bin/ricebowl-fingerprint-pam enable (undo with: sudo /usr/lib/ricebowl-wayland/bin/ricebowl-fingerprint-pam disable). Your password always keeps working.": "Das Hinzufügen ändert nichts an der Anmeldung. Damit Sperrbildschirm und Anmeldung zusätzlich einen Fingerabdruck akzeptieren, führt ein Administrator aus: sudo /usr/lib/ricebowl-wayland/bin/ricebowl-fingerprint-pam enable (rückgängig mit: sudo /usr/lib/ricebowl-wayland/bin/ricebowl-fingerprint-pam disable). Dein Passwort funktioniert immer weiter.",
    "Screenshot": "Bildschirmfoto",
    "Capture": "Aufnehmen",
    "Entire screen": "Ganzer Bildschirm",
    "Selection": "Auswahl",
    "Window": "Fenster",
    "Selection and Window: drag a rectangle with the mouse.":
        "Auswahl und Fenster: Ziehe mit der Maus ein Rechteck auf.",
    "5 seconds": "5 Sekunden",
    "10 seconds": "10 Sekunden",
    "Save to": "Sichern in",
    "Screenshots": "Bildschirmfotos",
    "Documents": "Dokumente",
    "Clipboard only": "Nur Zwischenablage",
    "Also copy saved pictures to the clipboard": "Gesicherte Bilder auch in die Zwischenablage kopieren",
    "Show the picture in the notification": "Das Bild in der Mitteilung zeigen",
    "Screenshot options are not valid": "Die Bildschirmfoto-Optionen sind ungültig",
    "The screenshot panel requires GTK 3 and PyGObject":
        "Das Bildschirmfoto-Fenster braucht GTK 3 und PyGObject",
    "The screenshot panel requires a graphical Wayland display":
        "Das Bildschirmfoto-Fenster braucht eine grafische Wayland-Anzeige",
    "Remembers the last 20 text copies, in memory only: nothing is written to disk and everything is gone when you log out or turn this off. Copies marked by password managers are never kept. Images and files are not kept.":
        "Merkt sich die letzten 20 Text-Kopien, nur im Arbeitsspeicher: nichts wird auf die Platte geschrieben, und alles ist beim Abmelden oder Ausschalten weg. Von Passwortmanagern markierte Kopien werden nie gespeichert. Bilder und Dateien werden nicht gespeichert.",
    "Open clipboard history": "Zwischenablage-Verlauf öffnen",
    "Shortcut": "Tastenkürzel",
    "Shift + Super + V opens the history.": "Umschalt + Super + V öffnet den Verlauf.",
    "Clipboard history is on": "Zwischenablage-Verlauf ist an",
    "Clipboard history is off and was cleared": "Zwischenablage-Verlauf ist aus und wurde gelöscht",
    "Opening clipboard history": "Zwischenablage-Verlauf wird geöffnet",
    "Auto": "Automatisch",
    "Appearance mode must be system, light, dark, or auto": "Das Erscheinungsbild muss System, Hell, Dunkel oder Automatisch sein",
    "Auto appearance needs two different times as HH:MM": "Automatisch braucht zwei verschiedene Zeiten als HH:MM",
    "Set Auto times": "Automatik-Zeiten setzen",
    "Auto: dark between": "Automatisch dunkel zwischen",
    "With Auto the desktop shell switches to dark at the first time and back at the second, while it runs. GTK and Qt apps pick the matching look only when the session starts.":
        "Mit Automatik wechselt die Desktop-Oberfläche zur ersten Zeit auf Dunkel und zur zweiten zurück, solange sie läuft. GTK- und Qt-Apps übernehmen das passende Aussehen erst beim Sitzungsstart.",
    "Auto appearance saved": "Automatisches Erscheinungsbild gespeichert",
    "Schedule": "Zeitplan",
    "Times": "Zeiten",
    "Location": "Standort",
    "Warmth": "Wärme",
    "Night Shift unavailable": "Night Shift nicht verfügbar",
    "Night Shift schedule": "Night-Shift-Zeitplan",
    "On until turned off": "An, bis es ausgeschaltet wird",
    "Custom schedule": "Eigener Zeitplan",
    "Sunset to sunrise": "Sonnenuntergang bis Sonnenaufgang",
    "Warms the screen colour in the evening to reduce blue light.":
        "Macht die Bildschirmfarbe abends wärmer, um Blaulicht zu verringern.",
    "From": "Von",
    "To": "Bis",
    "Warm from the first time until the second (24 h).": "Warm ab der ersten Zeit bis zur zweiten (24 h).",
    "Latitude": "Breitengrad",
    "Longitude": "Längengrad",
    "Needed for sunset and sunrise. Typed in by you, never looked up.":
        "Für Sonnenuntergang und -aufgang nötig. Von dir eingegeben, nie automatisch ermittelt.",
    "Less warm to more warm.": "Weniger warm bis wärmer.",
    "Install wlsunset or gammastep to change the screen colour.":
        "wlsunset oder gammastep installieren, um die Bildschirmfarbe zu ändern.",
    "Latitude and longitude must be numbers": "Breiten- und Längengrad müssen Zahlen sein",
    "Night Shift is on": "Night Shift ist an",
    "Night Shift is off": "Night Shift ist aus",
    "Apply Night Shift": "Night Shift anwenden",
    "Play alert sound": "Hinweiston abspielen",
    "Sound effects": "Soundeffekte",
    "Startup, Trash and notification sounds are not wired yet and not listed.":
        "Start-, Papierkorb- und Benachrichtigungstöne sind noch nicht angebunden und werden daher nicht aufgeführt.",
    "No sound player found (install pipewire-bin or pulseaudio-utils). Settings are saved but nothing can be played.":
        "Kein Klang-Player gefunden (pipewire-bin oder pulseaudio-utils installieren). Einstellungen werden gespeichert, aber es kann nichts abgespielt werden.",
    "Desktop widgets": "Desktop-Widgets",
    "Desktop Widgets": "Desktop-Widgets",
    "Desktop Widgets…": "Desktop-Widgets …",
    "Configure visibility, positions and weather location.":
        "Sichtbarkeit, Positionen und Wetterort einstellen.",
    "Desktop widgets, visibility, and weather location": "Desktop-Widgets, Sichtbarkeit und Wetterort",
    "Desktop widgets and weather location": "Desktop-Widgets und Wetterort",
    "Weather location": "Wetterort",
    "Play sound on login": "Ton beim Anmelden abspielen",
    "Play sound on logout": "Ton beim Abmelden abspielen",
    "Play sound for errors": "Ton bei Fehlern abspielen",
    "Play sound when emptying Trash": "Ton beim Leeren des Papierkorbs abspielen",
    "Play sound when connecting a device": "Ton beim Anschließen eines Geräts abspielen",
    "Play sound when removing a device": "Ton beim Entfernen eines Geräts abspielen",
    "Play a sound when a screenshot is taken": "Ton abspielen, wenn ein Bildschirmfoto aufgenommen wird",
    "Play feedback when the output volume is changed": "Rückmeldung abspielen, wenn die Ausgabelautstärke geändert wird",
    "Sound effects unavailable: {}": "Soundeffekte nicht verfügbar: {}",
    "Playing the alert sound": "Hinweiston wird abgespielt",
    "Alert volume is 0": "Hinweiston-Lautstärke ist 0",
    "No sound player or sound file found": "Kein Klang-Player oder keine Klangdatei gefunden",
    "Sound effects saved": "Soundeffekte gespeichert",
    "System sounds": "Systemklänge",
    "System sounds unavailable: {}": "Systemklänge nicht verfügbar: {}",
    "System sounds saved": "Systemklänge gespeichert",
    "Login, logout, error, notification, emptying the Trash and plugging or removing a drive each have their own sound in this rice.":
        "Anmeldung, Abmeldung, Fehler, Benachrichtigung, Leeren des Papierkorbs sowie das Einstecken oder Entfernen eines Laufwerks haben in diesem Rice jeweils einen eigenen Klang.",
    "Login, logout, error, notification, emptying the Recycle Bin and plugging or removing a drive each have their own sound in this rice.":
        "Anmeldung, Abmeldung, Fehler, Benachrichtigung, Leeren des Papierkorbs sowie das Einstecken oder Entfernen eines Laufwerks haben in diesem Rice jeweils einen eigenen Klang.",
    "Play system sounds": "Systemklänge abspielen",
    "System sound volume": "Lautstärke der Systemklänge",
    "System sound volume: {}%": "Lautstärke der Systemklänge: {}%",
    "System sound volume is 0": "Die Lautstärke der Systemklänge ist 0",
    "Play sample": "Hörprobe abspielen",
    "Playing the sample sound": "Hörprobe wird abgespielt",
    "Balance (left to right)": "Balance (links nach rechts)",
    "Clock format {}": "Uhrformat {}",
    "No matching settings. Try Wi-Fi, Sound, Display or Battery.": "Keine passenden Einstellungen. Versuche WLAN, Ton, Anzeige oder Batterie.",
    "Balance unavailable: {}": "Balance nicht verfügbar: {}",
    "Level meter unavailable: ": "Pegelanzeige nicht verfügbar: ",
    "Level meter unavailable: {}": "Pegelanzeige nicht verfügbar: {}",
    "Wallpaper applied": "Hintergrund angewendet",
    "Users & Groups": "Benutzer & Gruppen",
    "Account details, groups and password": "Kontodetails, Gruppen und Passwort",
    "Language & Region": "Sprache & Region",
    "Display language, formats, time format and first weekday": "Anzeigesprache, Formate, Zeitformat und erster Wochentag",
    "Personal": "Persönlich",
    "Wallpaper and Light/Dark appearance": "Hintergrundbild und Hell-/Dunkelmodus",
    "Desktop Background": "Schreibtischhintergrund",
    "Desktop Icons": "Schreibtischsymbole",
    "Choose which built-in icons appear on the Meridian desktop.": "Wähle, welche integrierten Symbole auf dem Meridian-Schreibtisch erscheinen.",
    "Files (Documents)": "Eigene Dateien (Dokumente)",
    "Trash": "Papierkorb",
    "Home Folder": "Persönlicher Ordner",
    "Pictures": "Bilder",
    "Music": "Musik",
    "Drives": "Laufwerke",
    "Removable Drives": "Wechseldatenträger",
    "Desktop icons updated": "Schreibtischsymbole aktualisiert",
    "Desktop icon settings must be a mapping": "Schreibtischsymbol-Einstellungen müssen ein Objekt sein",
    "Unknown desktop icon keys: {}": "Unbekannte Schreibtischsymbol-Schlüssel: {}",
    "Desktop icon {} must be a boolean": "Schreibtischsymbol {} muss ein Wahrheitswert sein",
    "Fill Screen": "Bildschirm füllen",
    "Fit to Screen": "In Bildschirm einpassen",
    "Stretch to Fill Screen": "Auf Bildschirm strecken",
    "Center": "Zentriert",
    "Tile": "Kacheln",
    "Your pictures": "Eigene Bilder",
    "Own galleries": "Eigene Galerien",
    "Add picture folder…": "Bilderordner hinzufügen…",
    "Choose a folder with pictures": "Ordner mit Bildern wählen",
    "Gallery added. All rices show it.": "Galerie hinzugefügt. Alle Rices zeigen sie.",
    "Remove gallery": "Galerie entfernen",
    "The pictures stay in their folder.": "Die Bilder bleiben in ihrem Ordner.",
    "Show more": "Mehr anzeigen",
    "Folder not reachable": "Ordner nicht erreichbar",
    "Your picture folders": "Deine Bilderordner",
    "No pictures": "Keine Bilder",
    "1 picture": "1 Bild",
    "{} pictures": "{} Bilder",
    "The gallery must be an existing folder": "Die Galerie muss ein vorhandener Ordner sein",
    "No more galleries can be added": "Es können keine weiteren Galerien hinzugefügt werden",
    "Loading…": "Wird geladen…",
    "Choose Picture…": "Bild wählen…",
    "Use Default": "Standard verwenden",
    "Battery": "Batterie",
    "Power mode, lid behavior, and display sleep": "Energiemodus, Deckelverhalten und Bildschirmruhe",
    "Screen lock timeout and lock security": "Sperrzeit und Sperrsicherheit",
    "Keyboard": "Tastatur",
    "Trackpad": "Trackpad",
    "Date & Time": "Datum & Uhrzeit",
    "Clock, timezone, and automatic time sync": "Uhr, Zeitzone und automatische Zeitsynchronisierung",
    "Dock & Menu Bar": "Dock & Menüleiste",
    "Dock size, edge, magnification, auto-hide, and Hot Corners": "Dock-Größe, Kante, Vergrößerung, Ausblenden und Aktive Ecken",
    "General · About": "Allgemein · Über",
    "Hardware, operating system, and RiceBowl version": "Hardware, Betriebssystem und RiceBowl-Version",
    "Do Not Disturb": "Nicht stören",
    "Silences incoming notification banners through the active RicePop/Mako notification service.":
        "Schaltet eingehende Mitteilungsbanner über den aktiven RicePop/Mako-Dienst stumm.",
    "Refresh Focus state": "Fokus-Status aktualisieren",
    "Appearance": "Erscheinungsbild",
    "Light": "Hell",
    "Dark": "Dunkel",
    "System": "System",
    "Screen Lock": "Bildschirmsperre",
    "Meridian uses swaylock (ext-session-lock) with a blurred wallpaper and centred avatar.":
        "Meridian nutzt swaylock (ext-session-lock) mit weichgezeichnetem Hintergrund und zentriertem Benutzerbild.",
    "Lock Screen Now": "Bildschirm jetzt sperren",
    "Open Battery & Sleep timeouts…": "Batterie- & Ruhezeiten öffnen…",
    "Dock": "Dock",
    "Bottom": "Unten",
    "Left": "Links",
    "Right": "Rechts",
    "Disable Magnification": "Vergrößerung ausschalten",
    "Enable Magnification": "Vergrößerung einschalten",
    "Disable Auto-Hide": "Automatisches Ausblenden ausschalten",
    "Enable Auto-Hide": "Automatisches Ausblenden einschalten",
    "Hot Corners": "Aktive Ecken",
    "Reset Hot Corners to Off": "Aktive Ecken zurücksetzen",
    "About This Computer": "Über diesen Computer",
    "Computer Name": "Computername",
    "Operating System": "Betriebssystem",
    "Kernel": "Kernel",
    "Processor": "Prozessor",
    "Memory": "Arbeitsspeicher",
    "Desktop Session": "Desktop-Sitzung",
    "Active Rice": "Aktiver Rice",
    "Enter Password": "Passwort eingeben",
    "Press Enter to unlock or Esc to clear.": "Enter entsperrt, Esc löscht die Eingabe.",
    "Locked": "Gesperrt",
    "swaylock owns authentication and draws the live input ring.":
        "swaylock übernimmt die Anmeldung und zeichnet den Eingabering.",
    "Search System Settings": "Systemeinstellungen durchsuchen",
    "Dock magnification updated": "Dock-Vergrößerung aktualisiert",
    "Dock auto-hide updated": "Automatisches Dock-Ausblenden aktualisiert",
    "Hot Corners reset to off": "Aktive Ecken ausgeschaltet",
    "Screen lock requested": "Bildschirmsperre angefordert",
    "Current mode: {}": "Aktueller Modus: {}",
    "Appearance set to {}": "Erscheinungsbild gesetzt auf {}",
    "Display sleep timeout: {}s · Idle suspend timeout: {}s":
        "Bildschirmruhe: {}s · Bereitschaft nach Inaktivität: {}s",
    "Lock screen policy unavailable: {}": "Sperrrichtlinie nicht verfügbar: {}",
    "Dock position saved: {}": "Dock-Position gespeichert: {}",
    "Dock icon size saved: {} px": "Dock-Symbolgröße gespeichert: {} px",
    "Position: {} · Icon size: {} px · Magnification: {} · Auto-hide: {}":
        "Position: {} · Symbolgröße: {} px · Vergrößerung: {} · Ausblenden: {}",
    "Top-left: {} · Top-right: {} · Bottom-left: {} · Bottom-right: {}":
        "Oben links: {} · Oben rechts: {} · Unten links: {} · Unten rechts: {}",
    "Choose either Luna or Meridian settings view":
        "Entweder die Luna- oder die Meridian-Einstellungsansicht wählen",
    "Not in RiceBowl Wayland session":
        "Nicht in einer RiceBowl-Wayland-Sitzung",
    "Owner-private RiceBowl config directory is unavailable":
        "Privates RiceBowl-Konfigurationsverzeichnis ist nicht verfügbar",
    "Unsupported Dock position":
        "Nicht unterstützte Dock-Position",
    "Appearance mode must be system, light, or dark":
        "Erscheinungsbild muss system, light oder dark sein",
    "Unsupported hot-corner action: {}":
        "Nicht unterstützte aktive Ecke: {}",
    "Meridian Shortcuts": "Meridian-Tastenkürzel",
    "Customize shell shortcuts and apply them live to the running Meridian session.":
        "Shell-Tastenkürzel anpassen und sofort in der laufenden Meridian-Sitzung übernehmen.",
    "Spotlight / App Finder": "Spotlight / App-Suche",
    "RiceBowl Menu": "RiceBowl-Menü",
    "Enterprise Wi-Fi": "Firmen-WLAN",
    "Control Center": "Kontrollzentrum",
    "Notification Center": "Mitteilungszentrale",
    "Apply shortcuts": "Tastenkürzel übernehmen",
    "Meridian shortcuts saved and reloaded":
        "Meridian-Tastenkürzel gespeichert und neu geladen",
    "Invalid shortcut key: {}": "Ungültige Tastenkombination: {}",
    "Display sleep timeout": "Bildschirmruhe",
    "Idle suspend timeout": "Bereitschaft nach Inaktivität",
    "Size": "Größe",
    "Magnification": "Vergrößerung",
    "Position on Screen": "Position auf dem Bildschirm",
    "Automatically hide and show the Dock": "Dock automatisch ein- und ausblenden",
    "Top Left": "Oben links",
    "Top Right": "Oben rechts",
    "Bottom Left": "Unten links",
    "Bottom Right": "Unten rechts",
    "Reset Hot Corners": "Aktive Ecken zurücksetzen",
}

# What the service layers (settings_backend, hardware_status, ...) report; see the module.
from .ui_catalog_backend import GERMAN_BACKEND, NOT_UI_BACKEND  # noqa: E402

GERMAN.update(GERMAN_BACKEND)
GERMAN.update({  # Phantom settings pages
    "Output volume: {}% · Muted": "Ausgabelautstärke: {} % · Stumm",
    "Output volume: {}%": "Ausgabelautstärke: {} %",
    "Microphone volume: {}% · Muted": "Mikrofonpegel: {} % · Stumm",
    "Microphone volume: {}%": "Mikrofonpegel: {} %",
    "output volume": "Ausgabelautstärke",
    "microphone volume": "Mikrofonpegel",
    "output": "Ausgabe",
    "microphone": "Mikrofon",
    " Changes apply immediately.": " Änderungen gelten sofort.",
    " Applies on next Phantom login.": " Gilt ab der nächsten Phantom-Anmeldung.",
    "Automatic light/dark wallpaper": "Hell/Dunkel automatisch wechseln",
    "Set default output": "Als Standardausgabe",
    "Set default microphone": "Als Standardmikrofon",
    "Set web browser": "Als Standard festlegen",
    "Set e-mail": "Als Standard festlegen",
    "Set file manager": "Als Standard festlegen",
    "Set terminal": "Als Standard festlegen",
    "Set text editor": "Als Standard festlegen",
    "Rice, icons, terminal and graphics": "Rice, Symbole, Terminal und Grafik",
    "Icons, widgets, clock and weather": "Symbole, Widgets, Uhr und Wetter",
    "Power & lock": "Energie & Sperre",
    "Screen lock, standby and energy profile": "Bildschirmsperre, Standby und Energieprofil",
})

# Reviewed literals in Control Panel sources that are never shown as UI text:
# desktop-entry keys, toolkit names and internal integrity errors.
NOT_UI = NOT_UI_BACKEND | frozenset({
    "RiceBowl: energy policy ignored: {}",
    "Gtk", "HasAccelerometer", "Gdk", "Chrome", "Classic", "Meridian", "Monospace", "Sans", "Serif", "Campus-WiFi",
    "Up", "Down", "Return", "Escape", "Tab", "Space", "Right \u2318", "Right \u2303", "Left \u2303",
    "Right \u2325", "Left \u2325",
    "W-space", "A-space", "W-c", "W-a", "C-Up", "W-Up", "W-n", "W-C-q", "W-l", "W-e", "W-S-e", "C-A-m",
    "TryExec", "Type", "Exec", "Hidden", "MimeType", "Categories", "TerminalEmulator",
    "Name", "Application", "LoginResult({}, {})", "RiceSpice",
    "Invalid saved monitor count", "Invalid saved monitor entry", "Invalid saved monitor JSON",
    "Unsupported saved monitor format", "Unsafe RiceBowl configuration directory",
    "Unsafe monitor preset lock", "Invalid automatic monitor trial state", "Invalid scale hint state",
    "Unsafe monitor restore request", "Invalid monitor restore request",
    "Unsupported monitor restore request", "Unsafe display guard lock",
    "Unsafe RiceBowl settings directory", "Cannot read private Luna settings",
    "Unsafe Luna settings file", "Luna settings exceed size limit", "Invalid Luna settings JSON",
    "Unsupported Luna settings version", "Cannot open Luna preference lock",
    "Unsafe Luna preference lock", "Expected exactly two boolean taskbar settings",
    "Unsafe taskbar preference directory", "Cannot open Luna taskbar preferences",
    "Unsafe Luna taskbar settings file", "Taskbar settings exceed size limit",
    "Invalid taskbar settings JSON", "Unsupported taskbar settings version",
    "Cannot acquire Luna taskbar lock", "Unsafe taskbar settings lock",
    "Pango", "GdkPixbuf", "Sans Bold 16",
})

_HOLE = re.compile(r"\{[A-Za-z0-9_]*\}")

SUPPORTED_LANGUAGES = ("en", "de", "ro", "fr", "es", "it", "pt", "nl", "pl")
# These have only the most common words; everything else is shown in English.
PARTIAL_LANGUAGES = frozenset(("fr", "es", "it", "pt", "nl", "pl"))

GERMAN.update({
    "partly English": "teilweise Englisch",
    "Default Apps": "Standardprogramme",
    "Web browser, mail, file manager, and terminal": "Webbrowser, E-Mail, Dateimanager und Terminal",
    "Desktop Rice": "Desktop-Rice",
    "Switch now (live)": "Jetzt wechseln (live)",
    "Restore previous live rice": "Vorheriges Live-Rice wiederherstellen",
    "Live rice switching is unavailable outside a running RiceBowl Wayland session.": "Live-Rice-Wechsel ist außerhalb einer laufenden RiceBowl-Wayland-Sitzung nicht verfügbar.",
    "Switched live to {}": "Live gewechselt auf {}",
    "Restored live rice to {}": "Live-Rice wiederhergestellt auf {}",
    "Session interface language": "Oberflächensprache dieser Sitzung",
    "Save session language": "Sitzungssprache speichern",
    "Session language saved; applies at next login": "Sitzungssprache gespeichert; gilt ab der nächsten Anmeldung",
    "Automatic (system locale)": "Automatisch (Systemsprache)",
    "Applies at the next login for this RiceBowl session only; system locale files stay unchanged.": "Gilt ab der nächsten Anmeldung nur für diese RiceBowl-Sitzung; Systemsprachdateien bleiben unverändert.",
    "Default applications": "Standardanwendungen",
    "Live rice switch failed": "Live-Rice-Wechsel fehlgeschlagen",
    "Live rice restore failed": "Live-Rice-Wiederherstellung fehlgeschlagen",
    "Saved": "Gespeichert",
    "Idle timeouts apply immediately in the live session. Lid and power-button inhibitors apply from the next RiceBowl login. Locking is also done before every stand by.": "Leerlauf-Zeitlimits gelten sofort in der laufenden Sitzung. Deckel- und Netzschalter-Regeln gelten ab der nächsten RiceBowl-Anmeldung. Vor jedem Standby wird ebenfalls gesperrt.",
    "Save & apply power options": "Energieoptionen speichern & anwenden",
    "Graphics & Memory Mode": "Grafik- & Speichermodus",
    "Compositor renderer": "Compositor-Renderer",
    "Auto (GPU — smooth, Nvidia & Gaming)": "Auto (GPU — flüssig, Nvidia & Gaming)",
    "Low-RAM (CPU pixman — lowest RAM)": "Wenig RAM (CPU-Pixman — minimaler RAM)",
    "Graphics mode saved (applies on next login)": "Grafikmodus gespeichert (gilt ab nächster Anmeldung)",
    "Modifier Keys": "Sondertasten",
    "Caps Lock": "Feststelltaste",
    "Ctrl": "Strg",
    "Swap Ctrl and Super": "Strg und Super tauschen",
    "Modifier keys saved": "Sondertasten gespeichert",
    "Play startup sound on login": "Startton bei Anmeldung abspielen",
    "Play sound when moving items to Trash": "Ton beim Verschieben in den Papierkorb",
    "Play sound for notifications": "Ton bei Benachrichtigungen",
    "Show Trash in Dock": "Papierkorb im Dock anzeigen",
    "Show unpinned running apps": "Nicht angeheftete laufende Apps anzeigen",
    "Show indicators for open applications": "Indikatoren für geöffnete Apps anzeigen",
    "Dock preferences saved": "Dock-Einstellungen gespeichert",
    "Shown on both the login screen and lock screen.": "Wird sowohl auf dem Anmelde- als auch auf dem Sperrbildschirm angezeigt.",
    "Preset avatars": "Vorgefertigte Profilbilder",
    "Text editor": "Texteditor",
    "PDF reader": "PDF-Betrachter",
    "Image viewer": "Bildbetrachter",
    "Music player": "Musikplayer",
    "Video player": "Videoplayer",
    "Archive manager": "Archivmanager",
    "Calendar": "Kalender",
    "Desktop Icons": "Desktopsymbole",
    "App shortcuts on Desktop": "App-Verknüpfungen auf dem Desktop",
    "Add application to Desktop": "Anwendung zum Desktop hinzufügen",
    "Add to Desktop": "Auf den Desktop",
    "Remove from Desktop": "Vom Desktop entfernen",
    "Added {} to Desktop": "{} zum Desktop hinzugefügt",
    "Removed {} from Desktop": "{} vom Desktop entfernt",
    "Choose a desktop rice to switch immediately (live) or save for your next login.": "Wähle ein Desktop-Rice, um sofort (live) zu wechseln oder es für die nächste Anmeldung zu speichern.",
    "Switch live to {}": "Live wechseln zu {}",
    "Account picture": "Kontobild",
    "Fingerprint": "Fingerabdruck",
    "Enrolled fingers: ": "Registrierte Finger: ",
    "none": "keine",
    "Enroll right index finger…": "Rechten Zeigefinger registrieren…",
    "Fingerprint enrolled": "Fingerabdruck registriert",
    "Remove enrolled fingerprints": "Registrierte Fingerabdrücke entfernen",
    "Fingerprints removed": "Fingerabdrücke entfernt",
    "Sounds": "Klänge",
    "Documents and media": "Dokumente und Medien",
    "Picture": "Bild",
    "Default Programs": "Standardprogramme",
    "Quick Launch": "Schnellstartleiste",
    "Quick Launch programs": "Schnellstart-Programme",
    "Add to Quick Launch": "Zur Schnellstartleiste hinzufügen",
    "Reset Quick Launch": "Schnellstart zurücksetzen",
    "Open Terminal": "Terminal öffnen",
    "Control Panel…": "Systemsteuerung…",
    "Desktop Icons & Apps…": "Desktopsymbole & Apps…",
    "Switch Desktop Rice…": "Desktop-Rice wechseln…",
    "System desktop icons": "System-Desktopsymbole",
    "Desktop icon preference saved": "Desktopsymbol-Einstellung gespeichert",
    "My Computer": "Arbeitsplatz",
    "My Documents": "Eigene Dateien",
    "Recycle Bin": "Papierkorb",
    "My Network Places": "Netzwerkumgebung",
})

FRENCH: dict[str, str] = {
    "Input": "Périphériques d'entrée",
    "Mouse": "Souris",
    "Touchpad": "Pavé tactile",
    "Controller": "Controller",
    "Touchscreen": "Écran tactile",
    "Shortcuts": "Raccourcis",
    "Refresh": "Actualiser",
    "Apply": "Appliquer",
    "Cancel": "Annuler",
    "OK": "OK",
    "Save": "Enregistrer",
    "Close": "Fermer",
    "System Settings": "Réglages Système",
    "Wi-Fi": "Wi-Fi",
    "Bluetooth": "Bluetooth",
    "Network": "Réseau",
    "Notifications": "Notifications",
    "Sound": "Son",
    "Focus": "Concentration",
    "Display": "Moniteur",
    "Desktop & Screen Saver": "Bureau et économiseur d'écran",
    "Battery": "Batterie",
    "Lock Screen": "Écran verrouillé",
    "Users & Groups": "Utilisateurs et groupes",
    "Fingerprint": "Empreinte digitale",
    "Keyboard": "Clavier",
    "Printers": "Imprimantes",
    "Trackpad": "Trackpad",
    "Language & Region": "Langue et région",
    "Date & Time": "Date et heure",
    "Dock & Menu Bar": "Dock et barre des menus",
    "Default Apps": "Applications par défaut",
    "Web browser, mail, file manager, and terminal": "Navigateur web, messagerie, gestionnaire de fichiers et terminal",
    "Default applications": "Applications par défaut",
    "General · About": "Général · À propos",
    "Desktop Rice": "Rice du bureau",
    "Switch now (live)": "Changer maintenant (en direct)",
    "Use at next login": "Utiliser à la prochaine connexion",
    "Restore previous live rice": "Restaurer le rice précédent",
    "Switched live to {}": "Basculé en direct vers {}",
    "Restored live rice to {}": "Rice restauré vers {}",
    "Session interface language": "Langue de l'interface de session",
    "Save session language": "Enregistrer la langue",
    "Session language saved; applies at next login": "Langue enregistrée ; appliquée à la prochaine connexion",
    "Automatic (system locale)": "Automatique (locale système)",
    "Appearance": "Apparence",
    "Light": "Clair",
    "Dark": "Sombre",
    "System": "Système",
    "Auto": "Automatique",
    "Web browser": "Navigateur web",
    "E-mail": "Courrier",
    "File manager": "Gestionnaire de fichiers",
    "Terminal": "Terminal",
    "Filter programs...": "Filtrer les programmes...",
    "Keyboard layout for this session": "Disposition du clavier pour cette session",
    "Switch layout for this session": "Changer la disposition de cette session",
    "partly English": "partiellement en anglais",
    "Language": "Langue",
    "Automatic": "Automatique",
    "Updates": "Mises à jour",
    "Software": "Logiciels",
    "Browser": "Navigateur",
    "Use rice browser style": "Utiliser le style de navigateur du rice",
    "Copy": "Copier",
    "Undo": "Annuler",
    "Redo": "Rétablir",
    "Color": "Couleur",
    "Size": "Taille",
    "Search": "Rechercher",
    "RiceBowl Clock": "Horloge RiceBowl",
    "RiceBowl Color Picker": "Pipette de couleur RiceBowl",
    "RiceBowl Font Viewer": "Visionneuse de polices RiceBowl",
    "Stopwatch": "Chronomètre",
    "Timer": "Minuteur",
    "Welcome to RiceBowl": "Bienvenue dans RiceBowl",
    "Skip": "Ignorer",
    "Apply and finish": "Appliquer et terminer",
}

SPANISH: dict[str, str] = {
    "Input": "Entrada",
    "Mouse": "Ratón",
    "Touchpad": "Panel táctil",
    "Controller": "Controller",
    "Touchscreen": "Pantalla táctil",
    "Shortcuts": "Atajos",
    "Refresh": "Actualizar",
    "Apply": "Aplicar",
    "Cancel": "Cancelar",
    "OK": "Aceptar",
    "Save": "Guardar",
    "Close": "Cerrar",
    "System Settings": "Ajustes del Sistema",
    "Wi-Fi": "Wi-Fi",
    "Bluetooth": "Bluetooth",
    "Network": "Red",
    "Notifications": "Notificaciones",
    "Sound": "Sonido",
    "Focus": "Concentración",
    "Display": "Pantalla",
    "Desktop & Screen Saver": "Escritorio y salvapantallas",
    "Battery": "Batería",
    "Lock Screen": "Pantalla de bloqueo",
    "Users & Groups": "Usuarios y grupos",
    "Fingerprint": "Huella dactilar",
    "Keyboard": "Teclado",
    "Printers": "Impresoras",
    "Trackpad": "Trackpad",
    "Language & Region": "Idioma y región",
    "Date & Time": "Fecha y hora",
    "Dock & Menu Bar": "Dock y barra de menús",
    "Default Apps": "Aplicaciones predeterminadas",
    "Web browser, mail, file manager, and terminal": "Navegador web, correo, gestor de archivos y terminal",
    "Default applications": "Aplicaciones predeterminadas",
    "General · About": "General · Acerca de",
    "Desktop Rice": "Rice del escritorio",
    "Switch now (live)": "Cambiar ahora (en vivo)",
    "Use at next login": "Usar en el próximo inicio",
    "Restore previous live rice": "Restaurar rice anterior",
    "Switched live to {}": "Cambiado en vivo a {}",
    "Restored live rice to {}": "Rice restaurado a {}",
    "Session interface language": "Idioma de la interfaz de sesión",
    "Save session language": "Guardar idioma",
    "Session language saved; applies at next login": "Idioma guardado; se aplica al iniciar sesión",
    "Automatic (system locale)": "Automático (configuración del sistema)",
    "Appearance": "Aspecto",
    "Light": "Claro",
    "Dark": "Oscuro",
    "System": "Sistema",
    "Auto": "Automático",
    "Web browser": "Navegador web",
    "E-mail": "Correo",
    "File manager": "Gestor de archivos",
    "Terminal": "Terminal",
    "Filter programs...": "Filtrar programas...",
    "Keyboard layout for this session": "Distribución de teclado para esta sesión",
    "Switch layout for this session": "Cambiar distribución de esta sesión",
    "partly English": "parcialmente en inglés",
    "Language": "Idioma",
    "Automatic": "Automático",
    "Updates": "Actualizaciones",
    "Software": "Software",
    "Browser": "Navegador",
    "Use rice browser style": "Usar estilo de navegador del rice",
    "Copy": "Copiar",
    "Undo": "Deshacer",
    "Redo": "Rehacer",
    "Color": "Color",
    "Size": "Tamaño",
    "Search": "Buscar",
    "RiceBowl Clock": "Reloj RiceBowl",
    "RiceBowl Color Picker": "Selector de color RiceBowl",
    "RiceBowl Font Viewer": "Visor de fuentes RiceBowl",
    "Stopwatch": "Cronómetro",
    "Timer": "Temporizador",
    "Welcome to RiceBowl": "Bienvenido a RiceBowl",
    "Skip": "Omitir",
    "Apply and finish": "Aplicar y finalizar",
}

ITALIAN: dict[str, str] = {
    "Input": "Input",
    "Mouse": "Mouse",
    "Touchpad": "Touchpad",
    "Controller": "Controller",
    "Touchscreen": "Touchscreen",
    "Shortcuts": "Scorciatoie",
    "Refresh": "Aggiorna",
    "Apply": "Applica",
    "Cancel": "Annulla",
    "OK": "OK",
    "Save": "Salva",
    "Close": "Chiudi",
    "System Settings": "Impostazioni di Sistema",
    "Wi-Fi": "Wi-Fi",
    "Bluetooth": "Bluetooth",
    "Network": "Rete",
    "Notifications": "Notifiche",
    "Sound": "Suono",
    "Focus": "Full immersion",
    "Display": "Schermo",
    "Desktop & Screen Saver": "Scrivania e salvaschermo",
    "Battery": "Batteria",
    "Lock Screen": "Schermata di blocco",
    "Users & Groups": "Utenti e gruppi",
    "Fingerprint": "Impronta digitale",
    "Keyboard": "Tastiera",
    "Printers": "Stampanti",
    "Trackpad": "Trackpad",
    "Language & Region": "Lingua e zona",
    "Date & Time": "Data e ora",
    "Dock & Menu Bar": "Dock e barra dei menu",
    "Default Apps": "App predefinite",
    "Web browser, mail, file manager, and terminal": "Browser web, posta, gestore file e terminale",
    "Default applications": "Applicazioni predefinite",
    "General · About": "Generali · Informazioni",
    "Desktop Rice": "Rice del desktop",
    "Switch now (live)": "Cambia ora (live)",
    "Use at next login": "Usa al prossimo accesso",
    "Restore previous live rice": "Ripristina rice precedente",
    "Switched live to {}": "Passato live a {}",
    "Restored live rice to {}": "Rice ripristinato a {}",
    "Session interface language": "Lingua interfaccia di sessione",
    "Save session language": "Salva lingua",
    "Session language saved; applies at next login": "Lingua salvata; attiva al prossimo accesso",
    "Automatic (system locale)": "Automatico (lingua di sistema)",
    "Appearance": "Aspetto",
    "Light": "Chiaro",
    "Dark": "Scuro",
    "System": "Sistema",
    "Auto": "Automatico",
    "Web browser": "Browser web",
    "E-mail": "Posta",
    "File manager": "Gestore file",
    "Terminal": "Terminale",
    "Filter programs...": "Filtra programmi...",
    "Keyboard layout for this session": "Layout tastiera per questa sessione",
    "Switch layout for this session": "Cambia layout per questa sessione",
    "partly English": "parzialmente in inglese",
    "Language": "Lingua",
    "Automatic": "Automatico",
    "Updates": "Aggiornamenti",
    "Software": "Software",
    "Browser": "Browser",
    "Use rice browser style": "Usa lo stile browser del rice",
    "Copy": "Copia",
    "Undo": "Annulla",
    "Redo": "Ripristina",
    "Color": "Colore",
    "Size": "Dimensione",
    "Search": "Cerca",
    "RiceBowl Clock": "Orologio RiceBowl",
    "RiceBowl Color Picker": "Selettore colore RiceBowl",
    "RiceBowl Font Viewer": "Visualizzatore font RiceBowl",
    "Stopwatch": "Cronometro",
    "Timer": "Timer",
    "Welcome to RiceBowl": "Benvenuto in RiceBowl",
    "Skip": "Salta",
    "Apply and finish": "Applica e termina",
}

PORTUGUESE: dict[str, str] = {
    "Input": "Entrada",
    "Mouse": "Rato",
    "Touchpad": "Touchpad",
    "Controller": "Controller",
    "Touchscreen": "Ecrã tátil",
    "Shortcuts": "Atalhos",
    "Refresh": "Atualizar",
    "Apply": "Aplicar",
    "Cancel": "Cancelar",
    "OK": "OK",
    "Save": "Guardar",
    "Close": "Fechar",
    "System Settings": "Definições do Sistema",
    "Wi-Fi": "Wi-Fi",
    "Bluetooth": "Bluetooth",
    "Network": "Rede",
    "Notifications": "Notificações",
    "Sound": "Som",
    "Focus": "Concentração",
    "Display": "Monitor",
    "Desktop & Screen Saver": "Ambiente de trabalho",
    "Battery": "Bateria",
    "Lock Screen": "Ecrã bloqueado",
    "Users & Groups": "Utilizadores e grupos",
    "Fingerprint": "Impressão digital",
    "Keyboard": "Teclado",
    "Printers": "Impressoras",
    "Trackpad": "Trackpad",
    "Language & Region": "Idioma e região",
    "Date & Time": "Data e hora",
    "Dock & Menu Bar": "Dock e barra de menus",
    "Default Apps": "Aplicações predefinidas",
    "Web browser, mail, file manager, and terminal": "Navegador web, correio, gestor de ficheiros e terminal",
    "Default applications": "Aplicações predefinidas",
    "General · About": "Geral · Acerca",
    "Desktop Rice": "Rice do ambiente",
    "Switch now (live)": "Mudar agora (ao vivo)",
    "Use at next login": "Usar no próximo início",
    "Restore previous live rice": "Restaurar rice anterior",
    "Switched live to {}": "Mudado ao vivo para {}",
    "Restored live rice to {}": "Rice restaurado para {}",
    "Session interface language": "Idioma da interface de sessão",
    "Save session language": "Guardar idioma",
    "Session language saved; applies at next login": "Idioma guardado; aplica-se no próximo início",
    "Automatic (system locale)": "Automático (sistema)",
    "Appearance": "Aspeto",
    "Light": "Claro",
    "Dark": "Escuro",
    "System": "Sistema",
    "Auto": "Automático",
    "Web browser": "Navegador web",
    "E-mail": "Correio",
    "File manager": "Gestor de ficheiros",
    "Terminal": "Terminal",
    "Filter programs...": "Filtrar programas...",
    "Keyboard layout for this session": "Esquema de teclado desta sessão",
    "Switch layout for this session": "Mudar esquema desta sessão",
    "partly English": "parcialmente em inglês",
    "Language": "Idioma",
    "Automatic": "Automático",
    "Updates": "Atualizações",
    "Software": "Software",
    "Browser": "Navegador",
    "Use rice browser style": "Usar estilo de navegador do rice",
    "Copy": "Copiar",
    "Undo": "Desfazer",
    "Redo": "Refazer",
    "Color": "Cor",
    "Size": "Tamanho",
    "Search": "Pesquisar",
    "RiceBowl Clock": "Relógio RiceBowl",
    "RiceBowl Color Picker": "Seletor de cores RiceBowl",
    "RiceBowl Font Viewer": "Visualizador de tipos RiceBowl",
    "Stopwatch": "Cronómetro",
    "Timer": "Temporizador",
    "Welcome to RiceBowl": "Bem-vindo ao RiceBowl",
    "Skip": "Ignorar",
    "Apply and finish": "Aplicar e concluir",
}

DUTCH: dict[str, str] = {
    "Input": "Invoer",
    "Mouse": "Muis",
    "Touchpad": "Touchpad",
    "Controller": "Controller",
    "Touchscreen": "Touchscreen",
    "Shortcuts": "Sneltoetsen",
    "Refresh": "Vernieuwen",
    "Apply": "Toepassen",
    "Cancel": "Annuleren",
    "OK": "OK",
    "Save": "Opslaan",
    "Close": "Sluiten",
    "System Settings": "Systeeminstellingen",
    "Wi-Fi": "Wifi",
    "Bluetooth": "Bluetooth",
    "Network": "Netwerk",
    "Notifications": "Meldingen",
    "Sound": "Geluid",
    "Focus": "Focus",
    "Display": "Beeldscherm",
    "Desktop & Screen Saver": "Bureaublad en schermbeveiliging",
    "Battery": "Batterij",
    "Lock Screen": "Toegangsscherm",
    "Users & Groups": "Gebruikers en groepen",
    "Fingerprint": "Vingerafdruk",
    "Keyboard": "Toetsenbord",
    "Printers": "Printers",
    "Trackpad": "Trackpad",
    "Language & Region": "Taal en regio",
    "Date & Time": "Datum en tijd",
    "Dock & Menu Bar": "Dock en menubalk",
    "Default Apps": "Standaardapps",
    "Web browser, mail, file manager, and terminal": "Webbrowser, e-mail, bestandsbeheer en terminal",
    "Default applications": "Standaardapplicaties",
    "General · About": "Algemeen · Over",
    "Desktop Rice": "Bureaublad-rice",
    "Switch now (live)": "Nu wisselen (live)",
    "Use at next login": "Bij volgende aanmelding gebruiken",
    "Restore previous live rice": "Vorige live-rice herstellen",
    "Switched live to {}": "Live gewisseld naar {}",
    "Restored live rice to {}": "Live-rice hersteld naar {}",
    "Session interface language": "Taal van deze sessie",
    "Save session language": "Sessietal opslaan",
    "Session language saved; applies at next login": "Taal opgeslagen; actief bij volgende aanmelding",
    "Automatic (system locale)": "Automatisch (systeemtaal)",
    "Appearance": "Weergave",
    "Light": "Licht",
    "Dark": "Donker",
    "System": "Systeem",
    "Auto": "Automatisch",
    "Web browser": "Webbrowser",
    "E-mail": "E-mail",
    "File manager": "Bestandsbeheer",
    "Terminal": "Terminal",
    "Filter programs...": "Programma's filteren...",
    "Keyboard layout for this session": "Toetsenbordindeling voor deze sessie",
    "Switch layout for this session": "Indeling voor deze sessie wisselen",
    "partly English": "gedeeltelijk in het Engels",
    "Language": "Taal",
    "Automatic": "Automatisch",
    "Updates": "Updates",
    "Software": "Software",
    "Browser": "Browser",
    "Use rice browser style": "Browserstijl van deze rice gebruiken",
    "Copy": "Kopiëren",
    "Undo": "Ongedaan maken",
    "Redo": "Opnieuw",
    "Color": "Kleur",
    "Size": "Grootte",
    "Search": "Zoeken",
    "RiceBowl Clock": "RiceBowl-klok",
    "RiceBowl Color Picker": "RiceBowl-kleurkiezer",
    "RiceBowl Font Viewer": "RiceBowl-lettertypeviewer",
    "Stopwatch": "Stopwatch",
    "Timer": "Timer",
    "Welcome to RiceBowl": "Welkom bij RiceBowl",
    "Skip": "Overslaan",
    "Apply and finish": "Toepassen en voltooien",
}

POLISH: dict[str, str] = {
    "Input": "Urządzenia wejściowe",
    "Mouse": "Mysz",
    "Touchpad": "Gładzik",
    "Controller": "Controller",
    "Touchscreen": "Ekran dotykowy",
    "Shortcuts": "Skróty",
    "Refresh": "Odśwież",
    "Apply": "Zastosuj",
    "Cancel": "Anuluj",
    "OK": "OK",
    "Save": "Zapisz",
    "Close": "Zamknij",
    "System Settings": "Ustawienia systemowe",
    "Wi-Fi": "Wi-Fi",
    "Bluetooth": "Bluetooth",
    "Network": "Sieć",
    "Notifications": "Powiadomienia",
    "Sound": "Dźwięk",
    "Focus": "Skupienie",
    "Display": "Ekran",
    "Desktop & Screen Saver": "Biurko i wygaszacz ekranu",
    "Battery": "Bateria",
    "Lock Screen": "Ekran blokady",
    "Users & Groups": "Użytkownicy i grupy",
    "Fingerprint": "Odcisk palca",
    "Keyboard": "Klawiatura",
    "Printers": "Drukarki",
    "Trackpad": "Gładzik",
    "Language & Region": "Język i region",
    "Date & Time": "Data i czas",
    "Dock & Menu Bar": "Dock i pasek menu",
    "Default Apps": "Domyślne aplikacje",
    "Web browser, mail, file manager, and terminal": "Przeglądarka, poczta, menedżer plików i terminal",
    "Default applications": "Domyślne aplikacje",
    "General · About": "Ogólne · Informacje",
    "Desktop Rice": "Rice pulpitu",
    "Switch now (live)": "Przełącz teraz (na żywo)",
    "Use at next login": "Użyj przy następnym logowaniu",
    "Restore previous live rice": "Przywróć poprzedni rice",
    "Switched live to {}": "Przełączono na żywo na {}",
    "Restored live rice to {}": "Przywrócono rice {}",
    "Session interface language": "Język interfejsu sesji",
    "Save session language": "Zapisz język sesji",
    "Session language saved; applies at next login": "Język zapisany; aktywny po ponownym logowaniu",
    "Automatic (system locale)": "Automatyczny (język systemu)",
    "Appearance": "Wygląd",
    "Light": "Jasny",
    "Dark": "Ciemny",
    "System": "Systemowy",
    "Auto": "Automatyczny",
    "Web browser": "Przeglądarka WWW",
    "E-mail": "Poczta",
    "File manager": "Menedżer plików",
    "Terminal": "Terminal",
    "Filter programs...": "Filtruj programy...",
    "Keyboard layout for this session": "Układ klawiatury dla tej sesji",
    "Switch layout for this session": "Zmień układ dla tej sesji",
    "partly English": "częściowo po angielsku",
    "Language": "Język",
    "Automatic": "Automatyczny",
    "Updates": "Aktualizacje",
    "Software": "Oprogramowanie",
    "Browser": "Przeglądarka",
    "Use rice browser style": "Użyj stylu przeglądarki tego rice",
    "Copy": "Kopiuj",
    "Undo": "Cofnij",
    "Redo": "Ponów",
    "Color": "Kolor",
    "Size": "Rozmiar",
    "Search": "Szukaj",
    "RiceBowl Clock": "Zegar RiceBowl",
    "RiceBowl Color Picker": "Pipeta kolorów RiceBowl",
    "RiceBowl Font Viewer": "Przeglądarka czcionek RiceBowl",
    "Stopwatch": "Stoper",
    "Timer": "Minutnik",
    "Welcome to RiceBowl": "Witamy w RiceBowl",
    "Skip": "Pomiń",
    "Apply and finish": "Zastosuj i zakończ",
}

CATALOGS: dict[str, dict[str, str]] = {
    "de": GERMAN,
    "fr": FRENCH,
    "es": SPANISH,
    "it": ITALIAN,
    "pt": PORTUGUESE,
    "nl": DUTCH,
    "pl": POLISH,
}


def catalog(lang: str) -> dict[str, str]:
    """The texts of one language; empty for English and for an unknown one."""
    if lang == "ro":  # as large as the German one: only read where it is used
        from .ui_catalog_ro import ROMANIAN
        return ROMANIAN
    return CATALOGS.get(lang, {})


def language(environ: Mapping[str, str] | None = None) -> str:
    """ISO-639-1 code in ``SUPPORTED_LANGUAGES`` from LC_ALL > LC_MESSAGES > LANGUAGE > LANG."""
    env = os.environ if environ is None else environ
    for key in ("LC_ALL", "LC_MESSAGES", "LANGUAGE", "LANG"):
        value = env.get(key, "")
        if value:
            primary = value.split(":", 1)[0]
            code = re.split(r"[_.@-]", primary, maxsplit=1)[0].lower()
            return code if code in SUPPORTED_LANGUAGES else "en"
    return "en"


_TEMPLATE_CACHE: dict[str, list[tuple[re.Pattern[str], str]]] = {}
_PREFIX_CACHE: dict[str, list[str]] = {}


def _templates(lang: str = "de") -> list[tuple[re.Pattern[str], str]]:
    cached = _TEMPLATE_CACHE.get(lang)
    if cached is None:
        built = []
        for english, target in catalog(lang).items():
            if _HOLE.search(english):
                parts = _HOLE.split(english)
                pattern = "(.+?)".join(re.escape(part) for part in parts)
                built.append((re.compile(f"^{pattern}$", re.S), target))
        _TEMPLATE_CACHE[lang] = built
        cached = built
    return cached


def _prefixes_for(lang: str) -> list[str]:
    cached = _PREFIX_CACHE.get(lang)
    if cached is None:
        cached = sorted((key for key in catalog(lang) if key.endswith((" ", ": "))), key=len, reverse=True)
        _PREFIX_CACHE[lang] = cached
    return cached


def translate(text: str, lang: str | None = None) -> str:
    """Localized text for an English msgid, template or prefix; else unchanged."""
    if not isinstance(text, str) or not text:
        return text
    active = lang or language()
    texts = catalog(active)
    if not texts:
        return text
    exact = texts.get(text)
    if exact is not None:
        return exact
    for pattern, target in _templates(active):
        match = pattern.match(text)
        if match:
            values = iter(texts.get(value, value) for value in match.groups())
            return _HOLE.sub(lambda _hole: next(values, ""), target)
    for prefix in _prefixes_for(active):
        if text.startswith(prefix) and len(text) > len(prefix):
            rest = text[len(prefix):]
            return texts[prefix] + texts.get(rest, rest)
    return text


_ = translate


def translate_widget_tree(widget, Gtk, lang: str | None = None) -> None:
    """Translate every text a built GTK view shows, at the one UI boundary.

    Labels with Pango markup, entries' typed text and combo values are left
    untouched (they can be user data or ids read back by the page code).
    """
    active = lang or language()
    if not catalog(active) or widget is None:
        return
    stack = [widget]
    while stack:
        item = stack.pop()
        try:
            if isinstance(item, Gtk.Window):
                title = item.get_title()
                if title:
                    item.set_title(translate(title, active))
            if isinstance(item, Gtk.Label) and not item.get_use_markup():
                text = item.get_label()
                translated = translate(text, active)
                if translated != text:
                    item.set_label(translated)
            elif isinstance(item, Gtk.Button) and not isinstance(item, Gtk.ComboBox):
                text = item.get_label()
                if text:
                    translated = translate(text, active)
                    if translated != text:
                        item.set_label(translated)
                        item.get_accessible().set_name(translated)
            elif isinstance(item, Gtk.Entry):
                hint = item.get_placeholder_text()
                if hint:
                    item.set_placeholder_text(translate(hint, active))
            elif isinstance(item, Gtk.Frame):
                text = item.get_label()
                if text:
                    item.set_label(translate(text, active))
            tip = item.get_tooltip_text()
            if tip:
                translated = translate(tip, active)
                if translated != tip:
                    item.set_tooltip_text(translated)
        except (AttributeError, TypeError):
            pass
        if isinstance(item, Gtk.Container):
            stack.extend(item.get_children())
