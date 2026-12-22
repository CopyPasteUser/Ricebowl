"""German catalog for text the Luna session shows OUTSIDE the Control Panel.

``ui_catalog`` (Control Panel) and ``ui_language.rs`` (native shell) stay the
catalogs for their surfaces. This module covers the Python-owned balloons the
session raises through ``notify-send`` into Mako: the "RiceBowl setup"
notice, the display-scale hint, the low-battery warning, the removable-drive
and Print Screen balloons. Same rules as the other catalogs:

* the English source text is the message id (gettext style);
* German when LC_ALL > LC_MESSAGES > LANGUAGE > LANG selects ``de``; every other
  language reads its texts from ``ui_catalog``; no system locale is changed;
* an id with holes (``{name}``) is a template; anything that is not a known id
  or template (a device label, an exception text) passes through unchanged;
* technical logs (stderr lines, exception texts, journal) stay English and are
  deliberately NOT translated; only text a person reads in a balloon is.

``tests/test_session_text.py`` fails when a user-visible literal in the
session paths has no German entry.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from . import ui_catalog

GERMAN: dict[str, str] = {
    # --- session setup balloon (session.py, session_services.py, energy_policy.py)
    "RiceBowl setup": "RiceBowl-Einrichtung",
    "No polkit authentication agent is installed: administrator prompts (mounting, "
    "power, network settings) cannot be answered. Install lxpolkit or policykit-1-gnome.":
        "Es ist kein Polkit-Authentifizierungsdienst installiert: Administratorabfragen "
        "(Einhängen, Energie, Netzwerkeinstellungen) können nicht beantwortet werden. "
        "Installieren Sie lxpolkit oder policykit-1-gnome.",
    "The {label} is not installed: {hint}.": "Das {label} ist nicht installiert: {hint}.",
    "network applet": "Netzwerk-Applet",
    "Bluetooth applet": "Bluetooth-Applet",
    "update notifier": "Update-Applet",
    "install network-manager-gnome (nm-applet) for the network tray icon and Wi-Fi passwords":
        "Installieren Sie network-manager-gnome (nm-applet) für das Netzwerksymbol im "
        "Infobereich und für WLAN-Kennwörter",
    "install blueman for Bluetooth pairing":
        "Installieren Sie blueman zum Koppeln von Bluetooth-Geräten",
    "Removable-drive balloons are unavailable: install {}.":
        "Hinweise zu Wechseldatenträgern sind nicht verfügbar: Installieren Sie {}.",
    "Low-battery warnings are unavailable: install libglib2.0-bin (gdbus) and "
    "libnotify-bin (notify-send).":
        "Warnungen bei niedrigem Akkustand sind nicht verfügbar: Installieren Sie "
        "libglib2.0-bin (gdbus) und libnotify-bin (notify-send).",
    "Screen-off timeout is unavailable: wlopm is not installed.":
        "Das Ausschalten des Bildschirms nach einer Wartezeit ist nicht verfügbar: "
        "wlopm ist nicht installiert.",
    "Power button and lid are handled by the system defaults: systemd-inhibit is not installed.":
        "Netztaste und Deckel folgen den Systemvorgaben: systemd-inhibit ist nicht installiert.",
    "The saved energy settings are damaged and were ignored. "
    "Save them again in the settings under Power.":
        "Die gespeicherten Energieeinstellungen sind beschädigt und wurden ignoriert. "
        "In den Einstellungen unter Energie bitte neu speichern.",
    # --- display scale hint (session.py)
    "Small text on this screen?": "Text auf diesem Bildschirm zu klein?",
    "{name} is a high-density panel. Try a {scale}x scale in Control Panel > Display; "
    "it is reverted unless you confirm.":
        "{name} ist ein Bildschirm mit hoher Pixeldichte. Probieren Sie in Systemsteuerung "
        "> Anzeige die Skalierung {scale}x; ohne Bestätigung wird sie zurückgesetzt.",
    # --- low battery (battery_watch.py)
    "Battery low": "Akkustand niedrig",
    "Save your work and plug in the charger.":
        "Speichern Sie Ihre Arbeit und schließen Sie das Netzteil an.",
    "Battery critically low": "Akkustand kritisch",
    "Plug in the charger now; the computer may shut down soon.":
        "Schließen Sie jetzt das Netzteil an; der Computer wird bald ausgeschaltet.",
    "Battery almost empty": "Akku fast leer",
    "The computer is about to stop; save your work.":
        "Der Computer hält gleich an; speichern Sie Ihre Arbeit.",
    # --- removable drives (udisks_watch.py)
    "Removable drive detected": "Wechseldatenträger erkannt",
    "Removable drive": "Wechseldatenträger",
    "Open": "Öffnen",
    "Eject": "Auswerfen",
    "{label} can now be removed.": "{label} kann jetzt entfernt werden.",
    "Open failed: {error}": "Öffnen fehlgeschlagen: {error}",
    "Eject failed: {error}": "Auswerfen fehlgeschlagen: {error}",
    "Neither gio nor xdg-open is installed":
        "Weder gio noch xdg-open ist installiert",
    # --- Print / Alt+Print (capture.py)
    "Screenshot saved": "Bildschirmfoto gespeichert",
    "Screenshot not saved": "Bildschirmfoto nicht gespeichert",
    "Screenshot copied to clipboard": "Bildschirmfoto in Zwischenablage kopiert",
    "Screenshot in {seconds} seconds": "Bildschirmfoto in {seconds} Sekunden",
    "The screenshot could not be copied to the clipboard.":
        "Das Bildschirmfoto konnte nicht in die Zwischenablage kopiert werden.",
    "Folder: {folder}": "Ordner: {folder}",
    "Also copied to the clipboard.": "Auch in der Zwischenablage.",
    "Not copied to the clipboard (wl-clipboard missing or error).":
        "Nicht in die Zwischenablage kopiert (wl-clipboard fehlt oder Fehler).",
    "A Wayland session and grim are required.":
        "Es wird eine Wayland-Sitzung und grim benötigt.",
    "The screen could not be captured.": "Der Bildschirm konnte nicht aufgenommen werden.",
    "Window selection needs slurp (not installed).":
        "Die Fensterauswahl benötigt slurp (nicht installiert).",
    "The selection was not valid.": "Die Auswahl war ungültig.",
    "The Screenshots folder cannot be created.":
        "Der Ordner Bildschirmfotos kann nicht angelegt werden.",
    "The capture failed.": "Die Aufnahme ist fehlgeschlagen.",
    "Screenshots": "Bildschirmfotos",
    "Screenshot": "Bildschirmfoto",
    # --- helper programs (helpers.py; the table labels are the message ids, "Terminal" is the same in German)
    "Application launcher": "Anwendungsstarter",
    "Open files and folders": "Dateien und Ordner öffnen",
    "No supported program is installed (looked for: {tools}).":
        "Es ist kein unterstütztes Programm installiert (gesucht: {tools}).",
    "{program} could not be started.": "{program} konnte nicht gestartet werden.",
}

_HOLE = re.compile(r"\{[A-Za-z0-9_]*\}")
_TEMPLATES: list[tuple[re.Pattern[str], str]] | None = None


def _templates() -> list[tuple[re.Pattern[str], str]]:
    global _TEMPLATES
    if _TEMPLATES is None:
        built = []
        for english, german in GERMAN.items():
            if _HOLE.search(english):
                pattern = "(.+?)".join(re.escape(part) for part in _HOLE.split(english))
                built.append((re.compile(f"^{pattern}$", re.S), german))
        _TEMPLATES = built
    return _TEMPLATES


def language(environ: Mapping[str, str] | None = None) -> str:
    return ui_catalog.language(environ)


def tr(text: str, environ: Mapping[str, str] | None = None) -> str:
    """Localized text for an English id or an already filled template, else unchanged."""
    if not isinstance(text, str) or not text:
        return text
    active = language(environ)
    if active != "de":
        return ui_catalog.translate(text, active)
    exact = GERMAN.get(text)
    if exact is not None:
        return exact
    for pattern, german in _templates():
        match = pattern.match(text)
        if match:
            values = iter(GERMAN.get(value, value) for value in match.groups())
            return _HOLE.sub(lambda _hole: next(values, ""), german)
    return ui_catalog.translate(text, "de")


def trf(template: str, environ: Mapping[str, str] | None = None, **values: object) -> str:
    """Translate a ``{name}`` template, then fill it (values are never translated)."""
    active = language(environ)
    text = (GERMAN if active == "de" else ui_catalog.catalog(active)).get(template)
    return (text or template).format(**values)


def decimal(text: str, environ: Mapping[str, str] | None = None) -> str:
    """Decimal separator of the session language ("12.5" -> "12,5" in German)."""
    return text if language(environ) == "en" else text.replace(".", ",")
