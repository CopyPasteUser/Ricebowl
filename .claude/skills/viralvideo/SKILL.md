---
name: viralvideo
description: Macht fertige Hochkant-Videos (TikTok, Shorts, Reels) aus einer kurzen Textdatei – Wissen, wahre Geschichten, Drama, Comedy, Grusel, Chat-Story, stumme Geschichte, Quiz, Simulation. Nutzen, sobald ein Video, eine Folge, eine Serie oder Videothemen gewünscht sind oder gefragt wird, was gerade viral geht.
argument-hint: "[Thema | trend | serie NAME | themen]"
model: sonnet
effort: medium
allowed-tools: Bash("${CLAUDE_SKILL_DIR}/vv" *), WebSearch
---

# Viralvideo

Ein Video ist eine Textdatei (Storyboard). Stimme, Schnitt, Geräusche und Bilder rechnet das Programm `vv`; der volle Aufruf lautet `"${CLAUDE_SKILL_DIR}/vv" BEFEHL`, immer als einzelner Befehl ohne `cd`, `&&` oder Umleitung, dann läuft er ohne Rückfrage. Gearbeitet wird im aktuellen Ordner. Diese Seite und ein Bauplan reichen für jedes Video, das Programm ist fertig getestet.

## Ablauf

1. **Auftrag**
   - *Thema genannt*: weiter mit 2.
   - *`trend`* („schau, was viral geht, und mach mir so eins“): `vv radar [genre]`. Nimm den Ausreißer, dessen Idee ohne Vorwissen in einem Satz klar ist, höchstens zwei zum Vergleich. `vv ansehen URL`, dann `trend.png` ansehen. Schreib drei Zeilen: **Hook** (was in 3 s passiert), **Motor** (warum man weiterschaut), **Neu** (was bei uns anders ist). Fertig, wenn Hook und Motor übernommen sind und unter „Neu“ Figuren, Thema und Ende eigene sind.
   - *`serie NAME`*: `serien/NAME/serie.md` lesen, nächste Folge in denselben Ordner schreiben. Gibt es die Serie noch nicht, erst nach `vv serien` anlegen.
   - *`themen`* oder neue Serie: `vv serien` ausgeben und danach vorgehen.
2. **Format**: ein Genre wählen (wissen, story, drama, comedy, grusel, chat, stumm, quiz, sim) und dessen Bauplan holen: `vv format drama`.
3. **Fakten**: für jede Zahl und jede Aussage zu Gesundheit, Recht oder Geschichte eine Quelle suchen (höchstens 3 Suchen) und als `quelle:` eintragen. Fiktion überspringt das. Fertig, wenn jede Zahl belegt ist.
4. **Storyboard** `NAME.txt` schreiben.
5. **Prüfen**: `vv bogen NAME.txt`, das Übersichtsbild einmal ansehen, alle Mängel in einem Zug ändern. Fertig, wenn jede Warnung behoben oder begründet ist und jedes Bild auch ohne Ton zum Satz passt.
6. **Rendern** (dauert etwa so lang wie das Video, Zeitlimit 10 min): `vv video NAME.txt` ergibt `fertig/NAME.mp4` und `fertig/NAME.post.txt`. Bei Serien eine Zeile in `serie.md` ergänzen. Antwort in höchstens 5 Zeilen: Pfad, Idee, Vorschlag für die nächste Folge.

## Goldene Regeln

- Der erste Satz dauert unter 3 Sekunden, hat höchstens 8 Wörter und zeigt sofort Konflikt, Gefahr oder Frage.
- Eine Zeile = ein Gedanke = ein Bild, 1,5–3 Sekunden. Sätze mit 3–9 Wörtern, gesprochenes Deutsch.
- Etwas Sichtbares läuft auf ein Ende zu: Zähler, Uhr, Tabelle, Zahl der Übrigen.
- Greifbar schlägt abstrakt: Dinge, die jeder kennt und sofort vor sich sieht.
- Schluss mit einer Frage mit 2–3 möglichen Antworten oder einem Cliffhanger.
- Länge: ab 61 s, wenn TikTok Geld zahlen soll; Comedy und Simulation dürfen kürzer sein.

## Storyboard-Sprache

```
titel: Schneesturm
marke: EINE REGEL IST GELOGEN · 1
stimme: edge de-DE-ChristophNeural +12%
look: papier
ton: puls
figur: tomate kopf=tomato hut=crown farbe=gruen schal=gelb gross=0.9 stimme=de-DE-TanjaNeural hoch=1.08
post: Text zum Posten #hashtags
quelle: Name – URL

@KÖRPERKERN 37,0 °C | 1.0
Dein Auto *steckt fest.* | auto sorge
Mitten im *Schneesturm.* | panik gesicht
TOMATE: Du bist *schuld!* | kueche tomate wut zeigt knick sorge
KNICK: Ich?
[1.2] | knick schock klang:donner
Was tust du? | wahl:1=Bleiben~automobile;2=Laufen~running-shoe
[2.5]
Morgen: die *Wüste.* | teaser:FOLGE_2;Wüste;Eine_Regel_ist_gelogen;Folgen_für_Folge_2
```

- **Zeile**: `Sprechertext mit *Betonung* | Bildwörter`. Ohne Bildwörter läuft das Bild weiter. `[1.2]` = 1,2 s ohne Sprache. `NAME:` = diese Figur spricht (Mund und Kamera folgen). `_` = Leerzeichen, `#` am Anfang = Kommentar.
- **Anzeige** oben links: `@NAME Wert | 0.8` gilt ab der nächsten Zeile (0–1 = Balken, unter 0.75 schlägt ein Herz). `@aus` blendet sie aus.
- **Look**: papier, comic, skizze, neon, pixel, vhs. **Ton**: puls, froh, grusel, still oder `musik.mp3 0.15`.
- **Stimmen**: de-DE-ChristophNeural, de-AT-JonasNeural, de-CH-JanNeural (m), de-DE-TanjaNeural, de-AT-IngridNeural, de-CH-LeniNeural (w); `hoch=` 0.85–1.2 macht daraus weitere. Alternativ `stimme: eleven VOICE_ID` oder `stimme: cmd BEFEHL {out} {text}`.

Bildwörter in beliebiger Reihenfolge; was fehlt, bleibt wie vorher:

- **Ort**: zimmer kueche flur schule buero strasse stadt gericht gefaengnis buehne labor burg wald berg schnee auto strand meer tiefsee himmel weltall wueste hoehle hoelle papier, oder `bild:foto.jpg`
- **Figuren**: Namen aus dem Kopf, `knick` (Papiermännchen) gibt es immer; bis zu 4. Wörter hinter einem Namen gelten für ihn. `ohne` = keine Figur. `kopf=` nimmt jedes Symbol als Kopf (tomato, robot, old-man, man-bald, girl, Berufe mit Mütze wie woman-police-officer, man-cook, man-astronaut). Jede Figur bekommt eine andere Kopfform und Farbe, damit man sie auf dem Handy sofort unterscheidet.
- **Stimmung**: ok froh frech sorge panik muede wut schock schlaf denk kalt tot
- **Haltung**: steht hoch zeigt friert denkt sitzt lenkt laeuft liegt `haelt:SYMBOL` `trinkt:SYMBOL`
- **Kamera**: weit halb nah gesicht, dazu rein raus links rechts wackel; weggelassen führt die Kamera selbst Regie. Bei zwei Figuren zeigen nah und gesicht nur, wer dran ist; beide zusammen zeigt halb. **Licht**: nacht dunkel blitz
- **Dinge**: `+symbol` daneben, `^symbol` über dem Kopf, `*symbol` groß im Bild. Symbole = englische Fluent-Emoji-Namen (`hot-beverage`); unsichere in einem Aufruf suchen: `vv symbol printer pool coat`.
- **Einblendungen**: `karte:REGEL_1;Text;symbol` · `zahl:25%;Unterzeile` · `balken:Luft=1;Wasser=25` · `wahl:1=A~symbol;2=B~symbol` (danach `[2.5]` = Countdown) · `stempel:GELOGEN` (STIMMT wird grün) · `koerper:brain;anatomical-heart` mit `raus`/`rein`/`blau` · `groesse:Maus=0,1m~mouse;Mensch=1,8m~person-standing` · `jahr:1851` · `teaser:OBEN;Titel;Unterzeile;Knopf`
- **Chat**: `chat` als Bildwort macht jede Sprecherzeile zur Nachricht, `ICH:` steht rechts.
- **Simulation**: `[sim] | arena:Pizza~pizza;Taco~taco;…` (4–8 Teilnehmer), danach steht `{sieger}` für den Gewinner, `*{sieger}` für sein Bild.
- **Klang**: `klang:` klopfen alarm applaus donner herz wumm ding oder Datei; alles andere vertont das Skript selbst.
