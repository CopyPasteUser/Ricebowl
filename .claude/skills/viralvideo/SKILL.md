---
name: viralvideo
description: Macht fertige Hochkant-Videos (TikTok, Shorts, Reels) in 3D oder 2D aus einer kurzen Textdatei, mit Stimmen, Musik und Geräuschen – Figur im Handy („Keep Dave Alive“), Roulette, „In this town …“, Wissen, wahre Geschichten, Drama, Comedy, Grusel, Chat-Story, stumme Geschichte, Quiz, Simulation. Nutzen, sobald ein Video, eine Folge, eine Serie oder Videothemen gewünscht sind oder gefragt wird, was gerade viral geht.
argument-hint: "[Thema | trend | serie NAME | themen]"
model: sonnet
effort: medium
allowed-tools: Bash("${CLAUDE_SKILL_DIR}/vv" *), WebSearch
---

# Viralvideo

Ein Video ist eine Textdatei (Storyboard). Stimmen, Schnitt, Musik, Geräusche und Bilder rechnet das Programm `vv`; der volle Aufruf lautet `"${CLAUDE_SKILL_DIR}/vv" BEFEHL`, immer als einzelner Befehl ohne `cd`, `&&` oder Umleitung, dann läuft er ohne Rückfrage. Gearbeitet wird im aktuellen Ordner. Diese Seite und ein Bauplan reichen für jedes Video, das Programm ist fertig getestet.

**Sprache:** Alles im Video und im Posting ist US-Englisch (größtes Publikum), außer der Nutzer nennt eine andere Sprache. Mit dem Nutzer selbst in seiner Sprache reden.

## Ablauf

1. **Auftrag**
   - *Thema genannt*: weiter mit 2.
   - *`trend`* („schau, was viral geht, und mach mir so eins“): `vv radar [genre]`. Nimm den Ausreißer, dessen Idee ohne Vorwissen in einem Satz klar ist, höchstens zwei zum Vergleich. `vv ansehen URL`, dann `trend.png` ansehen. Schreib drei Zeilen: **Hook** (was in 3 s passiert), **Motor** (warum man weiterschaut), **Neu** (was bei uns anders ist). Fertig, wenn Hook und Motor übernommen sind und unter „Neu“ Figuren, Thema und Ende eigene sind.
   - *`serie NAME`*: `serien/NAME/serie.md` lesen, nächste Folge in denselben Ordner schreiben. Gibt es die Serie noch nicht: `vv starten dave` für „Keep Dave Alive“, sonst erst nach `vv serien` anlegen.
   - *`themen`* oder neue Serie: `vv serien` ausgeben und danach vorgehen.
2. **Format**: ein Genre wählen (handy, roulette, stadt, wissen, story, drama, comedy, grusel, chat, stumm, quiz, sim) und dessen Bauplan holen: `vv format roulette`.
3. **Fakten**: für jede Zahl und jede Aussage zu Gesundheit, Recht, Geschichte oder echten Personen eine Quelle suchen (höchstens 3 Suchen) und als `quelle:` eintragen. Fiktion überspringt das. Zitate und „letzte Worte“ nur so, wie die Quelle sie schildert, viele berühmte sind erfunden. Fertig, wenn jede Zahl belegt ist.
4. **Storyboard** `NAME.txt` schreiben.
5. **Prüfen**: `vv bogen NAME.txt`, das Übersichtsbild einmal ansehen, alle Mängel in einem Zug mit dem Edit-Werkzeug ändern (andere Shell-Befehle als `vv` brauchen eine Freigabe). Fertig, wenn jede Warnung behoben oder begründet ist und jedes Bild auch ohne Ton zum Satz passt.
6. **Rendern** (Zeitlimit 10 min, im Hintergrund starten): `vv video NAME.txt` ergibt `fertig/NAME.mp4` und `fertig/NAME.post.txt`. Gefällt nur der Ton nicht: ändern und `vv ton NAME.txt`, das dauert Sekunden. Bei Serien eine Zeile in `serie.md` ergänzen. Antwort in höchstens 5 Zeilen: Pfad, Idee, Vorschlag für die nächste Folge.

## Goldene Regeln

- **Hook:** Der erste Satz dauert unter 3 Sekunden, hat höchstens 8 Wörter und zeigt sofort Konflikt, Gefahr oder Frage. `hook:` im Kopf wiederholt ihn groß in 2–5 Wörtern.
- **Reiz:** Eine Zeile = ein Gedanke = ein neues Bild, 1–2,5 Sekunden. Sätze mit 3–9 Wörtern, gesprochene Alltagssprache. Alle 5–8 Sekunden eine Wendung.
- **Motor:** Etwas Sichtbares läuft auf ein Ende zu: Zähler, Uhr, Tabelle, Zahl der Übrigen (`@…`).
- **Offene Frage:** Eine Frage wird gestellt und nie beantwortet, darüber streiten die Kommentare. In wahren Geschichten muss sie wirklich offen sein; niemals ein Rätsel erfinden, das längst gelöst ist.
- **Schleife:** Die letzte Zeile führt nahtlos in die erste zurück oder kündigt die nächste Folge an.
- **Stimmen:** Mindestens zwei Sprecher, dazu Regie am Zeilenanfang (siehe Stimme). Ein Satz laut, der nächste leise: Gleichklang ist der häufigste Grund zum Wegwischen.
- **Slang:** Höchstens einmal je Video, im Hook oder in der Pointe, nur wenn es sitzt und die Folge nicht ernst ist; viele Videos brauchen keinen. Frisch: cooked, aura, lowkey, no cap, locked in, crash out, W/L, touch grass, ragebait. Verbraucht: skibidi, 6-7, bussin, yeet, sheesh, on fleek, slay. Vor jeder neuen Serie kurz suchen, was gerade gilt.
- **Ernst:** Sobald es um Opfer geht, trägt die Zeile `stille` (keine Effekte, ruhige Stimme), ohne Slang und ohne Witz.
- **Länge:** ab 61 s, wenn TikTok Geld zahlen soll. Die Stimmen sprechen gut 3 Wörter je Sekunde, 61 s brauchen also mindestens 195 Wörter. Comedy, Grusel und Simulation dürfen kürzer sein.

## Storyboard-Sprache

```
titel: Pol Pot escaped
marke: ON THE LOOSE · #1
hook: One of them ESCAPED
stimme: Russell
look: 3d
ton: phonk
figur: polpot haut=mittel haar=kurz haarfarbe=grau form=rund farbe=nacht
figur: soldier haut=mittel muetze=schirm farbe=nacht schal=rot stimme=Hugh
post: Text zum Posten #hashtags
quelle: Name – URL

One of these dictators just *escaped.* | strasse nacht roulette:Stalin~@stalin;Pol_Pot~@polpot;Nero~@nero>Pol_Pot stempel:ESCAPED
[1.1] | =
(froh) And bro, you are *ultra cooked.* | polpot frech gesicht ^police-car-light
@YOU_STILL_OWN EVERYTHING | 1.0
SOLDIER: Don't lock your house! | flur soldier wut zeigt you sorge halb
(leise) He's found *dead.* | wald nacht polpot tot liegt klang:wumm
Or did *somebody* stop it? | papier wahl:1=His_heart~anatomical-heart;2=Somebody~detective
[2.2]
```

- **Zeile**: `Sprechertext mit *Betonung* | Bildwörter`. Ohne Bildwörter läuft das Bild weiter, auch bei `= klang:X` und `= musik:X`. `[1.2]` = 1,2 s ohne Sprache. `NAME:` = diese Figur spricht (Mund und Kamera folgen). `_` = Leerzeichen, `#` am Anfang = Kommentar.
- **Stimme**: `stimme: Trevor`, wahlweise mit Tempo (`Trevor +5%`); je Figur `stimme=NAME`. Erzähler: Trevor, Russell, Hugh, am_michael (vom Nutzer gewählt), Easton, Miles; Frauen: Zoey, Harper, Delia, Maeve, af_heart. Schauspieler: Old_Mortlake (raunender Totengräber), Azgorath (Dämon), The_Thing_Under_the_Stairs (Monster), Captain_Silas_Blackwater (Pirat), Fennick_the_Young_Elf (Kind), Fairy_Godmother (Oma), Master_Aldric (Zauberer), Grub_the_Ogre (Oger), Sir_Bramwell (Ritter), The_Snow_Queen, Morwenna_of_the_Deep. Alle laufen kostenlos auf dem eigenen Rechner und sprechen nur Englisch; für andere Sprachen Online-Stimmen wie `de-DE-FlorianMultilingualNeural`. Eigene Aufnahme des ganzen Textes: `stimme: datei aufnahme.m4a`.
- **Regie** in Klammern am Zeilenanfang: `(laut) (leise) (froh) (ernst) (spannung) (schnell) (langsam)`. Ohne Angabe entscheiden Satzzeichen und Stimmung der Figur. `*Wörter*` werden höher, lauter und länger gesprochen: je Zeile 1–2.
- **Anzeige** oben links: `@NAME Wert | 0.8` gilt ab der nächsten Zeile (0–1 = Balken, unter 0.75 schlägt ein Herz). `@aus` blendet sie aus.
- **Look**: 3d (braucht Chrome oder Chromium), papier, comic, skizze, neon, pixel, vhs.
- **Musik** `ton:` nach Stimmung der Folge, `musik:STIL` als Bildwort wechselt ab dieser Zeile (1–3 Wechsel, immer an einer Wendung): schleich (frech, heimlich) · uhr (Countdown) · spannung (Doku) · duster (Verbrechen) · grusel · episch · phonk (Angeber, Schurke) · froh · ruhig (warm) · wunder (Staunen) · drama (Seifenoper) · jagd (Verfolgung) · quiz · still, oder `musik.mp3 0.15`.
- **Geräusche** setzt das Programm selbst, gedämpft und ohne Wiederholung. `klang:` nur für etwas, das man im Bild sieht, höchstens viermal je Video.

Bildwörter in beliebiger Reihenfolge; Ort und Figuren bleiben, bis andere genannt werden, `nacht` und `dunkel` gelten nur für ihre Zeile:

- **Ort**: zimmer kueche flur schule buero strasse stadt gericht gefaengnis buehne labor burg wald berg schnee auto strand meer tiefsee himmel weltall wueste hoehle hoelle papier (leeres Studio), oder `bild:foto.jpg` (nur 2D)
- **Figuren**: Namen aus dem Kopf, bis zu 4. Wörter hinter einem Namen gelten für ihn; `menge` stellt Leute dahinter, `ohne` = keine Figur. Aussehen im Kopf: `haut=`blass hell mittel dunkel gruen blau grau rot · `haar=`glatze kurz scheitel zurueck pony lang dutt locken irokese kranz · `haarfarbe=` · `bart=`voll schnauzer buerste duenn spitz zopf · `brille=`rund eckig sonne · `muetze=`schirm barett zweispitz zylinder krone helm turban kappe wolle cowboy lorbeer · `form=`rund eckig schmal breit · `farbe=` · `gross=0.8`. `kopf=goose` nimmt ein Symbol als Kopf. Jede Figur bekommt andere Haare und Farben, damit man sie auf dem Handy sofort unterscheidet.
- **Stimmung**: ok froh frech sorge panik muede wut schock schlaf denk kalt tot
- **Haltung**: steht hoch zeigt friert denkt sitzt lenkt laeuft liegt `haelt:SYMBOL` `trinkt:SYMBOL`
- **Kamera**: weit halb nah gesicht oben, dazu rein raus links rechts wackel; weggelassen führt die Kamera selbst Regie. Bei zwei Figuren zeigen nah und gesicht nur, wer dran ist; beide zusammen zeigt halb. **Licht**: nacht dunkel blitz
- **Dinge**: `+symbol` daneben, `^symbol` über dem Kopf, `*symbol` groß im Bild (1–3). Symbole = englische Fluent-Emoji-Namen (`hot-beverage`); unsichere in einem Aufruf suchen: `vv symbol printer pool coat`.
- **Roulette**: `roulette:A~symbol;B~@figur;…>Treffer stempel:WORT`, 5–8 Einträge, danach immer `[1.1] | =`.
- **Hochhaus**: `haus:Shop~shopping-cart;Clinic~stethoscope;…` (von unten nach oben), danach fährt `haus:>Clinic` in diese Etage.
- **Einblendungen**: `karte:RULE_1;Text;symbol` · `zahl:25%;Unterzeile` · `balken:Air=1;Water=25` · `wahl:1=A~symbol;2=B~symbol` (danach `[2.2]` = Countdown) · `stempel:LIE` (TRUE wird grün) · `koerper:brain;anatomical-heart` mit `raus`/`rein`/`blau` · `groesse:Mouse=0.1m~mouse;Human=1.8m~person-standing` · `jahr:1851` · `teaser:OBEN;Titel;Unterzeile;Knopf`
- **Chat**: `chat` als Bildwort macht jede Sprecherzeile zur Nachricht, `ICH:` steht rechts.
- **Simulation**: `[sim] | arena:Pizza~pizza;Taco~taco;…` (4–8 Teilnehmer), danach steht `{sieger}` für den Gewinner, `*{sieger}` für sein Bild.
- **Klang**: `klang:` wusch wumm knall donner trommel spannung runter ding richtig falsch fail fanfare applaus kasse muenze handy klingeln tuerklingel wecker uhr kamera schloss papier platsch glitch puff wackel alarm herz klopfen kratzer, oder Datei.
