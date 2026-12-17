"""German for what the Control Panel's service layers say (6 December 2026).

``settings_backend``, ``hardware_status``, ``energy_policy`` and
``preferences`` raise messages and report state words ("Discharging",
"Fully charged") that the Control Panel shows as they are. They stay English
in the code (other front ends and the tests read them); this table is merged
into ``ui_catalog.GERMAN`` so the one translation boundary translates them.

Wording follows the XP-era German UI ("WLAN", "Akku", "Energieoptionen").
Messages that are only integrity errors on private files are translated too,
because the status strip shows them to the user unchanged.
"""

from __future__ import annotations

GERMAN_BACKEND: dict[str, str] = {
    # Battery state words (hardware_status.read_battery) and the Power page line.
    "Charging": "Wird geladen",
    "Fully charged": "Vollständig geladen",
    "Discharging": "Wird entladen",
    "Battery status unknown": "Akkustatus unbekannt",
    "Battery: {} · {}": "Akku: {} · {}",
    # Printer queue states (daily_settings.printers_snapshot) and the default marker.
    "printing": "druckt",
    "disabled": "deaktiviert",
    "idle": "bereit",
    "ready": "bereit",
    "default": "Standard",
    # Network page words that came from the service layer.
    "signal": "Signal",
    "Open (no password)": "Offen (ohne Passwort)",
    "Wi-Fi": "WLAN",
    "pair": "Koppeln",
    "trust": "Vertrauen",
    "connect": "Verbinden",
    "Bluetooth {} timed out": "Bluetooth-Vorgang „{}“ hat zu lange gedauert",
    # "<tool> is not installed" (timedatectl, nmcli, bluetoothctl, pactl, udisksctl, ...)
    **{f"{tool} is not installed": f"{tool} ist nicht installiert" for tool in (
        "timedatectl", "NetworkManager nmcli", "bluetoothctl", "labwc", "pactl", "brightnessctl",
        "udisksctl (udisks2)", "apt-get", "localectl", "lpoptions", "lpstat")},
    "swaylock is not installed; screen cannot be secured":
        "swaylock ist nicht installiert; der Bildschirm kann nicht gesichert werden",
    "busctl is not installed; logind is unreachable":
        "busctl ist nicht installiert; logind ist nicht erreichbar",
    "Wi-Fi radio/scan unavailable: ": "WLAN-Funk/-Suche nicht verfügbar: ",
    # settings_backend: time and date
    "System timezone inventory is invalid or incomplete":
        "Die Liste der Zeitzonen des Systems ist ungültig oder unvollständig",
    "Invalid automatic time selection": "Ungültige Auswahl für die automatische Uhrzeit",
    "Automatic time may have changed; outcome unknown; refresh before retrying":
        "Die automatische Uhrzeit wurde möglicherweise geändert; Ergebnis unbekannt; "
        "vor dem erneuten Versuch aktualisieren",
    "Automatic time may have changed; verification unavailable; refresh":
        "Die automatische Uhrzeit wurde möglicherweise geändert; keine Überprüfung möglich; aktualisieren",
    "Automatic time may have changed; verification failed":
        "Die automatische Uhrzeit wurde möglicherweise geändert; Überprüfung fehlgeschlagen",
    "Use YYYY-MM-DD HH:MM:SS local time": "Ortszeit im Format JJJJ-MM-TT HH:MM:SS eingeben",
    "Choose a valid local calendar date and time": "Wählen Sie ein gültiges Datum mit Uhrzeit",
    "System clock year is outside the supported range":
        "Das Jahr der Systemuhr liegt außerhalb des unterstützten Bereichs",
    "System time may have changed; outcome unknown; refresh before retrying":
        "Die Systemzeit wurde möglicherweise geändert; Ergebnis unbekannt; "
        "vor dem erneuten Versuch aktualisieren",
    "System time may have changed; NTP verification unavailable; refresh":
        "Die Systemzeit wurde möglicherweise geändert; NTP-Überprüfung nicht möglich; aktualisieren",
    "System time may have changed; automatic time was re-enabled; refresh":
        "Die Systemzeit wurde möglicherweise geändert; die automatische Uhrzeit wurde wieder "
        "eingeschaltet; aktualisieren",
    "System time may have changed; verification failed":
        "Die Systemzeit wurde möglicherweise geändert; Überprüfung fehlgeschlagen",
    "Choose a timezone from the current system list":
        "Wählen Sie eine Zeitzone aus der aktuellen Liste des Systems",
    "Timezone may have changed; outcome unknown; refresh before retrying":
        "Die Zeitzone wurde möglicherweise geändert; Ergebnis unbekannt; "
        "vor dem erneuten Versuch aktualisieren",
    "Timezone may have changed; verification unavailable; refresh":
        "Die Zeitzone wurde möglicherweise geändert; keine Überprüfung möglich; aktualisieren",
    "Timezone may have changed; verification failed":
        "Die Zeitzone wurde möglicherweise geändert; Überprüfung fehlgeschlagen",
    "Unsupported settings page": "Diese Einstellungsseite wird nicht unterstützt",
    # settings_backend: network profiles and Wi-Fi
    "NetworkManager profile request timed out or unavailable; refresh before retrying":
        "Die Anfrage an NetworkManager ist abgelaufen oder nicht verfügbar; "
        "vor dem erneuten Versuch aktualisieren",
    "NetworkManager rejected the profile request; the connection may have changed, "
    "refresh before retrying":
        "NetworkManager hat die Profilanfrage abgelehnt; die Verbindung wurde möglicherweise "
        "geändert, vor dem erneuten Versuch aktualisieren",
    "NetworkManager returned invalid profile data": "NetworkManager lieferte ungültige Profildaten",
    "Malformed NetworkManager escaped profile": "Fehlerhaftes NetworkManager-Profil",
    "Invalid NetworkManager active profile identity": "Ungültige Kennung eines aktiven NetworkManager-Profils",
    "Too many NetworkManager profiles": "Zu viele NetworkManager-Profile",
    "Malformed NetworkManager profile inventory": "Fehlerhafte NetworkManager-Profilliste",
    "Invalid or duplicate NetworkManager profile": "Ungültiges oder doppeltes NetworkManager-Profil",
    "Invalid NetworkManager profile label": "Ungültiger Name eines NetworkManager-Profils",
    "Unnamed profile": "Profil ohne Namen",
    "Select a saved network profile": "Wählen Sie ein gespeichertes Netzwerkprofil",
    "Network profile changed; refresh before applying":
        "Das Netzwerkprofil wurde geändert; vor dem Übernehmen aktualisieren",
    "Network profile may have changed; refresh the current state":
        "Das Netzwerkprofil wurde möglicherweise geändert; aktuellen Zustand aktualisieren",
    "Network profile may have changed; provider readback unavailable; refresh before retrying":
        "Das Netzwerkprofil wurde möglicherweise geändert; keine Rückmeldung des Dienstes; "
        "vor dem erneuten Versuch aktualisieren",
    "Network profile may have changed; provider verification failed; refresh":
        "Das Netzwerkprofil wurde möglicherweise geändert; Überprüfung fehlgeschlagen; aktualisieren",
    "Network profile identity changed during verification; refresh":
        "Die Kennung des Netzwerkprofils änderte sich während der Überprüfung; aktualisieren",
    "Wi-Fi radio state is unavailable": "Der Zustand des WLAN-Funks ist nicht verfügbar",
    "Wi-Fi selection must be explicit": "Die WLAN-Auswahl muss eindeutig sein",
    "Wi-Fi state changed; refresh before applying":
        "Der WLAN-Zustand hat sich geändert; vor dem Übernehmen aktualisieren",
    "Wi-Fi radio may have changed; outcome unknown; refresh before retrying":
        "Der WLAN-Funk wurde möglicherweise geändert; Ergebnis unbekannt; "
        "vor dem erneuten Versuch aktualisieren",
    "Wi-Fi may have changed; verification unavailable; refresh before retrying":
        "Das WLAN wurde möglicherweise geändert; keine Überprüfung möglich; "
        "vor dem erneuten Versuch aktualisieren",
    "Wi-Fi may have changed; verification failed":
        "Das WLAN wurde möglicherweise geändert; Überprüfung fehlgeschlagen",
    "Wi-Fi security scan returned too many access points":
        "Die Sicherheitssuche meldete zu viele Zugangspunkte",
    "Malformed NetworkManager Wi-Fi security scan": "Fehlerhafte WLAN-Sicherheitssuche von NetworkManager",
    "Wi-Fi security changed or conflicting access points share this name; refresh or use "
    "the NetworkManager connection editor":
        "Die WLAN-Sicherheit hat sich geändert oder mehrere Zugangspunkte teilen sich diesen Namen; "
        "aktualisieren oder den NetworkManager-Verbindungseditor verwenden",
    "Wi-Fi scan selection must be explicit": "Die Auswahl für die WLAN-Suche muss eindeutig sein",
    "Wi-Fi scan unavailable; reconnect NetworkManager and refresh":
        "WLAN-Suche nicht verfügbar; NetworkManager neu verbinden und aktualisieren",
    "Select a visible Wi-Fi network": "Wählen Sie ein sichtbares WLAN",
    "Wi-Fi network name is invalid": "Der WLAN-Name ist ungültig",
    "Wi-Fi network changed; scan again before connecting":
        "Das WLAN hat sich geändert; vor dem Verbinden erneut suchen",
    "Wi-Fi connection failed; saved credentials may be missing":
        "WLAN-Verbindung fehlgeschlagen; möglicherweise fehlen gespeicherte Zugangsdaten",
    "Wi-Fi may have changed; connection could not be verified":
        "Das WLAN wurde möglicherweise geändert; die Verbindung konnte nicht überprüft werden",
    "Wi-Fi authentication failed; check password or network settings":
        "WLAN-Anmeldung fehlgeschlagen; Kennwort oder Netzwerkeinstellungen prüfen",
    "This network requires an external authentication editor":
        "Dieses Netzwerk benötigt einen externen Editor für die Anmeldung",
    # settings_backend: Bluetooth
    "BlueZ Bluetooth service is unavailable": "Der Bluetooth-Dienst (BlueZ) ist nicht verfügbar",
    "Bluetooth selection must be explicit": "Die Bluetooth-Auswahl muss eindeutig sein",
    "Bluetooth adapter changed; refresh before applying":
        "Der Bluetooth-Adapter hat sich geändert; vor dem Übernehmen aktualisieren",
    "Bluetooth power may have changed; outcome unknown; refresh":
        "Bluetooth wurde möglicherweise geändert; Ergebnis unbekannt; aktualisieren",
    "Bluetooth power may have changed; verification unavailable; refresh":
        "Bluetooth wurde möglicherweise geändert; keine Überprüfung möglich; aktualisieren",
    "Bluetooth power state could not be verified":
        "Der Bluetooth-Zustand konnte nicht überprüft werden",
    "Bluetooth connection selection must be explicit":
        "Die Auswahl der Bluetooth-Verbindung muss eindeutig sein",
    "Bluetooth device changed; refresh before applying":
        "Das Bluetooth-Gerät hat sich geändert; vor dem Übernehmen aktualisieren",
    "Pair the device in a Bluetooth manager first":
        "Koppeln Sie das Gerät zuerst in einem Bluetooth-Manager",
    "Bluetooth connection may have changed; outcome unknown; refresh":
        "Die Bluetooth-Verbindung wurde möglicherweise geändert; Ergebnis unbekannt; aktualisieren",
    "Bluetooth connection may have changed; verification unavailable; refresh":
        "Die Bluetooth-Verbindung wurde möglicherweise geändert; keine Überprüfung möglich; aktualisieren",
    "Bluetooth connection change could not be verified":
        "Die Änderung der Bluetooth-Verbindung konnte nicht überprüft werden",
    "Turn Bluetooth on before scanning for devices":
        "Schalten Sie Bluetooth ein, bevor Sie nach Geräten suchen",
    "Bluetooth scan timed out or failed": "Die Bluetooth-Suche hat zu lange gedauert oder ist fehlgeschlagen",
    "Invalid Bluetooth device address": "Ungültige Bluetooth-Geräteadresse",
    "Bluetooth pairing failed; make sure the device is in pairing mode":
        "Das Koppeln ist fehlgeschlagen; das Gerät muss im Kopplungsmodus sein",
    "Removing Bluetooth device timed out": "Das Entfernen des Bluetooth-Geräts hat zu lange gedauert",
    "Could not remove Bluetooth device": "Das Bluetooth-Gerät konnte nicht entfernt werden",
    # settings_backend: power
    "The power service did not answer in time; nothing was confirmed":
        "Der Energiedienst hat nicht rechtzeitig geantwortet; nichts wurde bestätigt",
    "Power service could not complete the request":
        "Der Energiedienst konnte die Anfrage nicht ausführen",
    "Screen lock failed; nothing was requested": "Sperren fehlgeschlagen; es wurde nichts angefordert",
    "Screen lock failed; suspend was not requested":
        "Sperren fehlgeschlagen; Standby wurde nicht angefordert",
    "Unsupported power action": "Diese Energieaktion wird nicht unterstützt",
    "Power actions are disabled in isolated nested previews":
        "Energieaktionen sind in der abgeschotteten Vorschau ausgeschaltet",
    "Log Off is disabled in isolated nested previews":
        "Abmelden ist in der abgeschotteten Vorschau ausgeschaltet",
    "Log Off needs a labwc-managed session": "Abmelden erfordert eine von labwc verwaltete Sitzung",
    "Select a supported power profile": "Wählen Sie ein unterstütztes Energieprofil",
    "Power profile provider unavailable; refresh": "Der Energieprofil-Dienst ist nicht verfügbar; aktualisieren",
    "Power profile provider unavailable; refresh before applying":
        "Der Energieprofil-Dienst ist nicht verfügbar; vor dem Übernehmen aktualisieren",
    "Battery provider unavailable; refresh": "Der Akku-Dienst ist nicht verfügbar; aktualisieren",
    "Power profile changed; refresh before applying":
        "Das Energieprofil wurde geändert; vor dem Übernehmen aktualisieren",
    "Power profile is not supported by this device":
        "Dieses Energieprofil wird von diesem Gerät nicht unterstützt",
    "Power profile may have changed; outcome unknown; refresh":
        "Das Energieprofil wurde möglicherweise geändert; Ergebnis unbekannt; aktualisieren",
    "Power profile may have changed; verification unavailable; refresh":
        "Das Energieprofil wurde möglicherweise geändert; keine Überprüfung möglich; aktualisieren",
    "Power profile change could not be verified":
        "Die Änderung des Energieprofils konnte nicht überprüft werden",
    "Power profile change failed": "Das Energieprofil konnte nicht geändert werden",
    # hardware_status: Wi-Fi, display, audio
    "NetworkManager nmcli is unavailable": "nmcli von NetworkManager ist nicht verfügbar",
    "NetworkManager Wi-Fi scan failed or timed out":
        "Die WLAN-Suche von NetworkManager ist fehlgeschlagen oder hat zu lange gedauert",
    "Wi-Fi scan options must be explicit booleans": "Die Optionen der WLAN-Suche müssen eindeutig sein",
    "Wi-Fi state must be boolean": "Der WLAN-Zustand muss ein oder aus sein",
    "Wi-Fi radio request timed out or failed":
        "Die Anfrage an den WLAN-Funk hat zu lange gedauert oder ist fehlgeschlagen",
    "NetworkManager could not verify the requested Wi-Fi state":
        "NetworkManager konnte den gewünschten WLAN-Zustand nicht überprüfen",
    "There is no connected Wi-Fi interface": "Es gibt keine verbundene WLAN-Schnittstelle",
    "Wi-Fi disconnect timed out": "Das Trennen des WLANs hat zu lange gedauert",
    "NetworkManager could not disconnect Wi-Fi": "NetworkManager konnte das WLAN nicht trennen",
    "Wi-Fi connection timed out": "Die WLAN-Verbindung hat zu lange gedauert",
    "Could not join this Wi-Fi network; saved credentials may be missing":
        "Verbindung mit diesem WLAN nicht möglich; möglicherweise fehlen gespeicherte Zugangsdaten",
    "Select a valid Wi-Fi SSID": "Wählen Sie einen gültigen WLAN-Namen",
    "Wi-Fi SSID is not valid UTF-8": "Der WLAN-Name ist kein gültiges UTF-8",
    "Wi-Fi SSIDs must not exceed 32 bytes": "WLAN-Namen dürfen höchstens 32 Byte lang sein",
    "Wi-Fi password request timed out or failed":
        "Die Kennwortanfrage hat zu lange gedauert oder ist fehlgeschlagen",
    "Wi-Fi authentication failed; check the password or use the network editor":
        "WLAN-Anmeldung fehlgeschlagen; Kennwort prüfen oder den Netzwerkeditor verwenden",
    "Brightness must be between 1 and 100 percent": "Die Helligkeit muss zwischen 1 und 100 Prozent liegen",
    "Brightness adjustment failed": "Die Helligkeit konnte nicht geändert werden",
    "Brightness change was not verified; check backlight permissions":
        "Die Helligkeitsänderung wurde nicht bestätigt; Berechtigungen der Hintergrundbeleuchtung prüfen",
    "Select an installed audio output": "Wählen Sie ein vorhandenes Audioausgabegerät",
    "Audio output selection failed": "Das Audioausgabegerät konnte nicht gewählt werden",
    "Audio output could not be verified": "Das Audioausgabegerät konnte nicht überprüft werden",
    "Microphone volume must be between 0 and 100": "Die Mikrofonlautstärke muss zwischen 0 und 100 liegen",
    "Microphone level could not be verified": "Die Mikrofonlautstärke konnte nicht überprüft werden",
    "Microphone mute must be boolean": "Die Mikrofonstummschaltung muss ein oder aus sein",
    "Microphone mute could not be verified": "Die Mikrofonstummschaltung konnte nicht überprüft werden",
    "Audio volume must be an integer from 0 to 100": "Die Lautstärke muss eine ganze Zahl von 0 bis 100 sein",
    "Unable to set verified audio volume": "Die Lautstärke konnte nicht bestätigt eingestellt werden",
    "Unable to verify mute state": "Der Stummschaltungszustand konnte nicht überprüft werden",
    # hardware_status: Bluetooth
    "Bluetooth power must be boolean": "Der Bluetooth-Zustand muss ein oder aus sein",
    "Bluetooth radio is hardware-blocked (check the laptop switch)":
        "Der Bluetooth-Funk ist per Hardware gesperrt (Schalter am Laptop prüfen)",
    "rfkill is not installed; Bluetooth was not turned on":
        "rfkill ist nicht installiert; Bluetooth wurde nicht eingeschaltet",
    "Bluetooth radio could not be unblocked": "Der Bluetooth-Funk konnte nicht entsperrt werden",
    "Bluetooth adapter did not appear after unblocking":
        "Der Bluetooth-Adapter ist nach dem Entsperren nicht erschienen",
    "Bluetooth radio is blocked by rfkill; unblock it in system settings":
        "Der Bluetooth-Funk ist durch rfkill gesperrt; in den Systemeinstellungen entsperren",
    "Bluetooth radio is blocked by rfkill; unblock it in system settings; "
    "Bluetooth was not turned on":
        "Der Bluetooth-Funk ist durch rfkill gesperrt; in den Systemeinstellungen entsperren; "
        "Bluetooth wurde nicht eingeschaltet",
    "No Bluetooth adapter accessible through bluetoothctl or system D-Bus":
        "Kein Bluetooth-Adapter über bluetoothctl oder den System-D-Bus erreichbar",
    "Bluetooth power may have changed; outcome unknown; refresh before retrying":
        "Bluetooth wurde möglicherweise geändert; Ergebnis unbekannt; "
        "vor dem erneuten Versuch aktualisieren",
    "Bluetooth power may have changed; verification failed; refresh":
        "Bluetooth wurde möglicherweise geändert; Überprüfung fehlgeschlagen; aktualisieren",
    "Bluetooth power may have changed; readback unavailable; refresh":
        "Bluetooth wurde möglicherweise geändert; keine Rückmeldung; aktualisieren",
    "Bluetooth power changed externally; refresh before retrying":
        "Bluetooth wurde von außen geändert; vor dem erneuten Versuch aktualisieren",
    "Bluetooth power change could not be verified: ":
        "Die Bluetooth-Änderung konnte nicht überprüft werden: ",
    "Connection target must be boolean": "Das Verbindungsziel muss ein oder aus sein",
    "Select a valid Bluetooth device address": "Wählen Sie eine gültige Bluetooth-Geräteadresse",
    "Select a valid Bluetooth address": "Wählen Sie eine gültige Bluetooth-Adresse",
    "Bluetooth device is not currently known": "Das Bluetooth-Gerät ist derzeit nicht bekannt",
    "Bluetooth device identity ambiguous; rescan before connecting":
        "Das Bluetooth-Gerät ist nicht eindeutig; vor dem Verbinden erneut suchen",
    "Bluetooth device identity is ambiguous; rescan before pairing":
        "Das Bluetooth-Gerät ist nicht eindeutig; vor dem Koppeln erneut suchen",
    "Bluetooth device identity changed; rescan before retrying":
        "Das Bluetooth-Gerät hat sich geändert; vor dem erneuten Versuch erneut suchen",
    "Pair the device in Bluetooth settings first":
        "Koppeln Sie das Gerät zuerst in den Bluetooth-Einstellungen",
    "Switch Bluetooth on before connecting devices":
        "Schalten Sie Bluetooth ein, bevor Sie Geräte verbinden",
    "Switch Bluetooth on before pairing": "Schalten Sie Bluetooth ein, bevor Sie koppeln",
    "Bluetooth device action could not be verified: ":
        "Die Aktion am Bluetooth-Gerät konnte nicht überprüft werden: ",
    "Bluetooth connection may have changed; verification failed; refresh":
        "Die Bluetooth-Verbindung wurde möglicherweise geändert; Überprüfung fehlgeschlagen; aktualisieren",
    "Bluetooth connection may have changed; readback unavailable; refresh":
        "Die Bluetooth-Verbindung wurde möglicherweise geändert; keine Rückmeldung; aktualisieren",
    "Bluetooth connection changed externally; refresh before retrying":
        "Die Bluetooth-Verbindung wurde von außen geändert; vor dem erneuten Versuch aktualisieren",
    "Discover the Bluetooth device in system settings first":
        "Suchen Sie das Bluetooth-Gerät zuerst in den Systemeinstellungen",
    "BlueZ system D-Bus and bluetoothctl are unavailable":
        "Der BlueZ-System-D-Bus und bluetoothctl sind nicht verfügbar",
    "Bluetooth pairing timed out; use system Bluetooth settings":
        "Das Koppeln hat zu lange gedauert; die Bluetooth-Systemeinstellungen verwenden",
    "Pairing needs an agent or passkey; use system Bluetooth settings":
        "Das Koppeln benötigt einen Agenten oder Schlüssel; die Bluetooth-Systemeinstellungen verwenden",
    "BlueZ pairing failed; approve any system passkey dialog or use Bluetooth settings":
        "Das Koppeln über BlueZ ist fehlgeschlagen; einen Schlüsseldialog des Systems bestätigen "
        "oder die Bluetooth-Einstellungen verwenden",
    "Bluetooth pairing outcome unknown; refresh devices before retrying":
        "Ergebnis des Koppelns unbekannt; vor dem erneuten Versuch die Geräte aktualisieren",
    "Bluetooth pairing was not verified": "Das Koppeln wurde nicht bestätigt",
    "Bluetooth discovery finished but its device list is unavailable":
        "Die Suche ist beendet, aber die Geräteliste ist nicht verfügbar",
    # energy_policy and preferences (shown in the Power and input pages)
    "Unexpected energy policy fields": "Unerwartete Felder in den Energieoptionen",
    "Unsupported energy policy version": "Nicht unterstützte Version der Energieoptionen",
    "RiceBowl configuration directory is not private":
        "Der RiceBowl-Konfigurationsordner ist nicht privat",
    "Power button and lid are handled by the system defaults: systemd-inhibit is not installed.":
        "Ein/Aus-Taste und Deckel folgen den Systemvorgaben: systemd-inhibit ist nicht installiert.",
    "Screen-off timeout is unavailable: wlopm is not installed.":
        "Die Zeit bis zum Ausschalten des Bildschirms ist nicht verfügbar: wlopm ist nicht installiert.",
    "Unexpected RiceSpice preference fields": "Unerwartete Felder in den Systemsteuerungs-Einstellungen",
    "Unsupported RiceSpice preference value": "Nicht unterstützter Wert in den Systemsteuerungs-Einstellungen",
    "RiceSpice preferences exceed the size limit":
        "Die Systemsteuerungs-Einstellungen überschreiten die Größenbegrenzung",
    "Unsupported RiceSpice preference version":
        "Nicht unterstützte Version der Systemsteuerungs-Einstellungen",
    "RiceBowl settings directory must not be group-writable":
        "Der RiceBowl-Einstellungsordner darf für die Gruppe nicht beschreibbar sein",
    "Duplicate private RiceBowl settings JSON key": "Doppelter Schlüssel in den privaten RiceBowl-Einstellungen",
    "Cannot read private RiceSpice preferences":
        "Die privaten Systemsteuerungs-Einstellungen können nicht gelesen werden",
    "Unsafe RiceSpice preference file": "Unsichere Datei der Systemsteuerungs-Einstellungen",
    "Invalid RiceSpice preference JSON": "Ungültige Datei der Systemsteuerungs-Einstellungen",
    "Invalid legacy RiceSpice preference fields": "Ungültige alte Felder in den Systemsteuerungs-Einstellungen",
    "Invalid RiceSpice preference fields": "Ungültige Felder in den Systemsteuerungs-Einstellungen",
    "Unsafe RiceSpice preference lock": "Unsichere Sperrdatei der Systemsteuerungs-Einstellungen",
    "Preferences changed elsewhere; refresh before applying":
        "Die Einstellungen wurden anderswo geändert; vor dem Übernehmen aktualisieren",
    "Private labwc rc.xml exceeds maximum size": "Die private labwc-Datei rc.xml ist zu groß",
    "Private labwc rc.xml is not valid XML": "Die private labwc-Datei rc.xml ist kein gültiges XML",
    "Unexpected labwc XML document": "Unerwartetes labwc-XML-Dokument",
    "Cannot read the session compositor settings":
        "Die Compositor-Einstellungen der Sitzung können nicht gelesen werden",
    "Could not apply the input settings": "Die Eingabeeinstellungen konnten nicht angewendet werden",
    "not set": "nicht festgelegt",
    # notifications.py: what the Notifications page says when the host is missing or changed
    # (translated here, the module itself is not touched).
    "RicePop host configuration changed": "Die RicePop-Konfiguration hat sich geändert",
    "Untrusted RicePop session configuration": "Nicht vertrauenswürdige RicePop-Sitzungskonfiguration",
    "Unsafe RicePop session configuration": "Unsichere RicePop-Sitzungskonfiguration",
    "RicePop changes require an owned RiceBowl Wayland notification host":
        "RicePop-Änderungen erfordern einen eigenen Benachrichtigungsdienst der RiceBowl-Wayland-Sitzung",
    "Mako controls or D-Bus ownership tools are missing":
        "Mako-Steuerung oder Werkzeuge für D-Bus-Besitzer fehlen",
    "Mako mode inventory is unavailable": "Die Mako-Modusliste ist nicht verfügbar",
    "Ambiguous Mako mode inventory": "Mehrdeutige Mako-Modusliste",
    "Invalid Mako mode inventory": "Ungültige Mako-Modusliste",
    "Mako modes are unreachable": "Mako-Modi sind nicht erreichbar",
    "Notification owner changed": "Der Besitzer der Benachrichtigungen hat gewechselt",
    "Do Not Disturb expects explicit boolean states": "Nicht stören erwartet einen eindeutigen Ein/Aus-Zustand",
    "Do Not Disturb changed; refresh before retrying":
        "Nicht stören wurde geändert; vor dem erneuten Versuch aktualisieren",
    "Do Not Disturb verification failed": "Die Überprüfung von Nicht stören ist fehlgeschlagen",
    "Do Not Disturb may have changed; outcome unknown; refresh before retrying":
        "Nicht stören wurde möglicherweise geändert; Ergebnis unbekannt; "
        "vor dem erneuten Versuch aktualisieren",
    "Do Not Disturb may have changed; verification unavailable; refresh":
        "Nicht stören wurde möglicherweise geändert; keine Überprüfung möglich; aktualisieren",
    "Unverified D-Bus owner": "Nicht überprüfter D-Bus-Besitzer",
    "No notification owner PID": "Keine Prozesskennung des Benachrichtigungsdienstes",
    "Invalid notification owner command": "Ungültiger Befehl des Benachrichtigungsdienstes",
    "Another application owns notifications": "Ein anderes Programm besitzt die Benachrichtigungen",
    "RiceBowl does not own the active Mako notification host":
        "RiceBowl besitzt den aktiven Mako-Benachrichtigungsdienst nicht",
    "RicePop notification host is not owned by this RiceBowl session":
        "Der RicePop-Benachrichtigungsdienst gehört nicht zu dieser RiceBowl-Sitzung",
    "Wayland notification host is unreachable": "Der Wayland-Benachrichtigungsdienst ist nicht erreichbar",
    "D-Bus notification inventory tools are missing":
        "Werkzeuge für die D-Bus-Benachrichtigungsliste fehlen",
    "Mako notification inventory is unavailable": "Die Mako-Benachrichtigungsliste ist nicht verfügbar",
    "Active notification inventory is ambiguous": "Die Liste aktiver Benachrichtigungen ist mehrdeutig",
    "Notification host response is oversized": "Die Antwort des Benachrichtigungsdienstes ist zu groß",
    "Notification host returned invalid JSON": "Der Benachrichtigungsdienst lieferte ungültiges JSON",
    "Notification list must be an array": "Die Benachrichtigungsliste muss eine Liste sein",
    "Unexpected Mako D-Bus response": "Unerwartete Mako-D-Bus-Antwort",
    "Unsupported Mako read operation": "Nicht unterstützte Mako-Leseoperation",
    "Duplicate notification JSON key": "Doppelter Schlüssel in den Benachrichtigungsdaten",
    "Notification entry is invalid": "Ungültiger Benachrichtigungseintrag",
    "Invalid Mako notification entry": "Ungültiger Mako-Benachrichtigungseintrag",
    "Invalid Mako notification property": "Ungültige Eigenschaft einer Mako-Benachrichtigung",
    "Invalid Mako notification urgency": "Ungültige Dringlichkeit einer Mako-Benachrichtigung",
    "Invalid Mako notification ID": "Ungültige Kennung einer Mako-Benachrichtigung",
    "Invalid Mako notification actions": "Ungültige Aktionen einer Mako-Benachrichtigung",
    "Invalid Mako notification text": "Ungültiger Text einer Mako-Benachrichtigung",
    "Notification text is invalid": "Der Benachrichtigungstext ist ungültig",
    "Notification actions are invalid": "Die Benachrichtigungsaktionen sind ungültig",
    "Notification action is invalid": "Die Benachrichtigungsaktion ist ungültig",
    "RicePop notification host changed while reading the inbox":
        "Der RicePop-Benachrichtigungsdienst hat sich beim Lesen des Posteingangs geändert",
    "Invalid RicePop inbox selection": "Ungültige Auswahl im RicePop-Posteingang",
    "RicePop notification changed; refresh the inbox":
        "Die RicePop-Benachrichtigung hat sich geändert; Posteingang aktualisieren",
    "Invalid RicePop inbox host identity": "Ungültige Kennung des RicePop-Benachrichtigungsdienstes",
    "RicePop notification host restarted; refresh the inbox":
        "Der RicePop-Benachrichtigungsdienst wurde neu gestartet; Posteingang aktualisieren",
    "Invalid private RicePop selection": "Ungültige private RicePop-Auswahl",
    "Invalid private RicePop action list": "Ungültige private RicePop-Aktionsliste",
    "Notification ID must be a nonzero uint32": "Die Benachrichtigungskennung muss eine Zahl größer 0 sein",
    "Notification is no longer active": "Die Benachrichtigung ist nicht mehr aktiv",
    "RicePop notification actions changed; refresh the inbox":
        "Die Aktionen der RicePop-Benachrichtigung haben sich geändert; Posteingang aktualisieren",
    "RicePop notification host changed before dismissal":
        "Der RicePop-Benachrichtigungsdienst hat sich vor dem Schließen geändert",
    "RicePop notification host changed before action":
        "Der RicePop-Benachrichtigungsdienst hat sich vor der Aktion geändert",
    "Notification dismissal was not confirmed; refresh the inbox before retrying":
        "Das Schließen wurde nicht bestätigt; vor dem erneuten Versuch den Posteingang aktualisieren",
    "Notification dismissal outcome unknown; refresh the inbox before retrying":
        "Ergebnis des Schließens unbekannt; vor dem erneuten Versuch den Posteingang aktualisieren",
    "Action key is invalid": "Der Aktionsschlüssel ist ungültig",
    "Notification action is no longer available": "Die Benachrichtigungsaktion ist nicht mehr verfügbar",
    "Notification action was not confirmed; refresh the inbox before retrying":
        "Die Aktion wurde nicht bestätigt; vor dem erneuten Versuch den Posteingang aktualisieren",
    "Notification action outcome unknown; refresh the inbox before retrying":
        "Ergebnis der Aktion unbekannt; vor dem erneuten Versuch den Posteingang aktualisieren",
}

# Literals of these modules that are protocol or property names, never shown.
NOT_UI_BACKEND = frozenset({
    "Timezone", "CanNTP", "CanSuspend", "Suspend", "CanPowerOff", "PowerOff", "CanReboot",
    "Reboot", "CanHibernate", "Hibernate", "D-Bus", "Device", "Paired", "Unknown",
    "HighContrast", "ListNotifications", "ListHistory", r"Volume:\s*([0-9.]+)",
})
