# Rezept: animierte Hochkant-Videos mit Claude

Stand 22.12.2026. Aufrufzahlen selbst ausgelesen, sofern keine andere Quelle dabeisteht. „Üblich“ ist der Median der letzten Videos eines Kanals.

## 1. Was gerade läuft

| Format | Kanal | üblich | bestes | Warum es zieht |
|---|---|---|---|---|
| Wahre Geschichte mit verstecktem Prinzip | Ricks Clips (YouTube) | 4,0 Mio. | 37 Mio. | absurde Handlung zuerst, Erklärung erst nach rund 70 % |
| Kuriose Fakten | Zack D. Films (YouTube) | 3,6 Mio. | 34 Mio. | Alltagsding plus „Wie geht das?“ |
| Stumme Tiergeschichte | cuteandchubbycat | 2,5 Mio. | 61,3 Mio. | Ungerechtigkeit und Rache, ohne Sprache weltweit verständlich |
| Drama-Serie | ai.cinema021 (Fruit Love Island) | 750k | 40,1 Mio. | fester Cast, Beziehungen, offenes Ende |
| Kurz-Sitcom | 3ddamien | 740k | 4,2 Mio. | trockener Dauerspruch, 30 s |
| Drama-Serie | cinemanimationstories (dein Link 1) | 405k | 4,3 Mio. | Folge beginnt mitten in der Gefahr |
| Zeitreise aus Ich-Sicht | chloe.vs.history | 234k | 3,0 Mio. | eine Figur, jede Folge eine andere Epoche |
| Was wäre wenn | whatif.sim | 83k | 3,6 Mio. | Sekunden-Zähler und Körper in Gefahr |
| Grusel mit Entscheidung | inkwell.dilemmas | 51k | 9,9 Mio. | Regeln, Uhrzeit, zwei Türen |
| Skurrile Fakten | tearobloxxxx (dein Link 2) | 27k | 3,5 Mio. | „Sie sind nicht für den Griff da“; wirkt wie ein Sammelkanal für fremde Videos |

Nur ein Teil davon ist nachweislich mit Claude gebaut (whatif.sim beschreibt es selbst). Katzen- und Fruchtserien kommen aus KI-Videomodellen, Ricks Clips nennt seine Werkzeuge nicht. Übernehmen lässt sich überall die Bauweise.

### Fünf Muster hinter den Treffern

1. **Die Idee schlägt den Aufwand.** Das 9,9-Mio.-Video besteht aus schlichten 2D-Bildern. Bei anaximander.app liegt derselbe Stil einmal bei 1,2 Mio. und meist um 1.000.
2. **Greifbar schlägt abstrakt.** Gleiche Machart bei whatif.sim: Wasser verschwindet 2,2 Mio., Wasserstoff verschwindet 101k.
3. **Zuschauerwünsche ziehen.** Der größte Hit von whatif.sim (3,6 Mio.) kam aus den Kommentaren. Die Neuauflage desselben Themas holte 6k.
4. **Formate nutzen sich ab.** whatif.sim fiel von üblich 276k auf 10k, inkwell von 308k auf 16k, Serien verlieren meist nach Teil 4 bis 6. Deshalb Staffeln und mehrere Formate nebeneinander.
5. **Schnelle Schnitte sind nicht der Grund.** 6 von 9 zerlegten Hits haben in den ersten 8 Sekunden keinen harten Schnitt. Besser trennt die Like-Quote: Treffer meist 4 bis 15 %, Flops meist unter 2,7 %.

Dazu passen zwei Auswertungen von Anbietern (Eigeninteresse beachten): Bei Revid sind 17 der 100 größten TikToks 2026 KI-gemacht, Platz 1 ist ein Katzencartoon mit 532 Mio. Virlo sieht Schock-Aussagen als beste Einstiegsart und stumme Clips beim 1,59-Fachen der Aufrufe.

## 2. Wie die Videos gebaut sind

- **Einstieg:** ein Satz, sofort Konflikt, Gefahr oder Frage. Kein Logo, keine Begrüßung.
- **Motor:** etwas Sichtbares läuft auf ein Ende zu, zum Beispiel Sekunden, Körpertemperatur, Uhrzeit oder „noch 3 übrig“.
- **Takt:** ein Gedanke je Bild. Das 3,5-Mio.-Video hat rund 175 Wörter in 67 s, im Schnitt 3,7 Wörter je Satz.
- **Wendung:** nach etwa zwei Dritteln kippt die Erwartung.
- **Ende:** Frage mit zwei Antworten oder Abbruch vor der Auflösung.
- **Ton:** Stimme vorn, Geräusch auf jeder Handlung, meist −14 bis −16 LUFS. Das Programm stellt −14 ein.
- **Technik bei whatif.sim (eigene Angabe):** Ein Satz Idee, dann schreibt Claude eine Szenendatei aus fertigen Bausteinen, prüft Einzelbilder und lässt den Laptop rendern. Genau dieses Prinzip nutzt der Skill, nur mit einer viel kürzeren Szenendatei.

## 3. So arbeitest du

Einmal einrichten, im Ordner deines Ricebowl-Repos (Node ab 18, ffmpeg und Python 3 vorausgesetzt):

```
git fetch origin claude/cool-hopper-b1a534
mkdir -p ~/.claude/skills
git archive FETCH_HEAD .claude/skills/viralvideo | tar -x -C ~/.claude/skills --strip-components=2
~/.claude/skills/viralvideo/vv einrichten
```

Danach in einem eigenen, leeren Ordner starten:

```
mkdir -p ~/videos && cd ~/videos && claude --model sonnet --effort medium --strict-mcp-config
```

| Du schreibst | Es passiert |
|---|---|
| `/viralvideo trend` | misst, was über dem Üblichen läuft, zerlegt das beste Video und baut daraus eine eigene Folge |
| `/viralvideo trend grusel` | dasselbe nur für ein Genre |
| `/viralvideo Warum Gähnen ansteckt` | Video zu deinem Thema |
| `/viralvideo themen` | 8 bewertete Themen zur Auswahl |
| `/viralvideo serie angeklagt` | legt die Serie an oder schreibt die nächste Folge |

Ergebnis: `fertig/NAME.mp4` (1080×1920) und `fertig/NAME.post.txt` mit Posting-Text und Quellen. Kleine Änderungen machst du selbst in `NAME.txt` und renderst mit `vv video NAME.txt`. Das kostet keine Tokens. (`vv` liegt in `~/.claude/skills/viralvideo/`.)

## 4. Verbrauch, Modell, Thinking

Drei echte Durchläufe mit diesem Skill, vom Auftrag bis zum fertigen Video:

| Auftrag | Modell, Thinking | Schritte | neue Tokens | erneut gelesen (Cache) | geschrieben | Wert nach API-Preisen | Ergebnis |
|---|---|---|---|---|---|---|---|
| `trend`, Comedy 30 s | Sonnet, medium | 17 | 112k | 1,47 Mio. | 9,6k | 0,52 $ | eigene Idee mit Pointe |
| Thema, Geschichte 63 s | Sonnet, medium | 14 | 55k | 1,14 Mio. | 9,7k | 0,35 $ | starker Einstieg, Figuren, Wendung |
| dasselbe Thema | Haiku, medium | 22 | 99k | 1,75 Mio. | 15,7k | 0,04 $ | aufgezählte Fakten, Bilder stehen bis 9 s |

Der zweite Lauf profitierte vom Zwischenspeicher des ersten. Einzeln gestartet läge er bei rund 0,50 $. Rechne also mit **etwa einem halben Dollar je Video**. Mit einem Abo zahlst du das nicht extra, es zählt auf dein 5-Stunden- und Wochenlimit. Eine Umrechnung in Prozent veröffentlicht Anthropic nicht. Schau deshalb vor und nach dem ersten Video in `/usage`.

**Empfehlung**

- **Alltag: Sonnet mit Thinking „medium“.** Beides ist im Skill fest eingestellt, gilt aber nur für die Antwort auf den Aufruf. Starte deshalb gleich mit `--model sonnet --effort medium`, dann laufen auch Nachfragen günstig. Andere Thinking-Stufen sind nicht getestet.
- **Haiku** ist für Drehbücher zu schwach (siehe Tabelle). Für Posting-Texte und kleine Korrekturen dürfte es reichen.
- **Opus** lohnt sich höchstens einmal je Serie für das Konzept. Es kostet je Token das Doppelte und ist hier nicht getestet.

**Weiter sparen**

- Rund die Hälfte der Kosten im ersten Lauf war Start-Ballast: 63k Tokens für Plugins, Skills und Projektregeln, die bei jedem Schritt mitlaufen. In einem leeren Ordner mit `--strict-mcp-config` waren es in zwei Tests nur noch rund 30k. Damit kommt ein Thema-Video rechnerisch auf etwa 0,40 $. Nicht benötigte Plugins abzuschalten senkt es weiter, `/context` zeigt deinen Stand.
- Für jedes Video eine neue Unterhaltung beginnen (`/clear`).
- Texte selbst in `NAME.txt` ändern und mit `vv video NAME.txt` rendern: 0 Tokens.
- In Serien `serie.md` pflegen. Dann entfallen Recherche und Figurensuche.

## 5. Themen finden

1. **Radar:** `vv radar` vergleicht jedes neue Video mit dem Üblichen seines Kanals. Ein x20-Treffer auf einem kleinen Kanal sagt mehr als 1 Mio. auf einem großen.
2. **Kommentare:** Wünsche unter deinen Videos sammeln und an Claude geben.
3. **Suchvorschläge** in TikTok und YouTube zu „Was passiert, wenn …“ und „Warum …“.
4. **Dauerthemen:** Listen verbreiteter Irrtümer, kuriose Erfindungen, seltsame Berufe, dazu der Kalender mit 10 Tagen Vorlauf.

Jedes Thema bekommt je 0 bis 2 Punkte: greifbar, betrifft „dich“, steigert sich, bricht einen Glauben, in einem Satz klar, mit unseren Bildern machbar. Ab 9 von 12 produzieren.

## 6. Eigene Formate und Serien

Kopierte Videos nimmt TikTok aus den Empfehlungen, wenn nichts Neues dazukommt. Deshalb übernimmt der Skill nur Einstieg und Motor, nie Figuren, Text oder Ende. Elf fertige Serienideen stehen in `serien.md`, fünf Beispielfolgen in `beispiele/`:

- **Klingt dumm, hat funktioniert:** Wahre Geschichten, die mit einer absurden Tat beginnen. Beispiel: „Sie versenkten ein Flugzeug im Wasser.“
- **Kevin hat keine Ahnung:** Du kannst etwas, also machst du alles. Kevin kann nichts und bekommt Kekse.
- **Eine Regel ist gelogen:** Du steckst in Gefahr, bekommst drei Regeln, eine ist ein Mythos.
- **Angeklagt:** Alltagsdinge vor Gericht. Die Kommentare sind die Jury, das Urteil eröffnet die nächste Folge.
- **Essens-Liga:** Simulation mit Tabelle. Die Zuschauer schicken Herausforderer.

**Testplan:** drei Formate mit je vier Folgen. Nach 72 Stunden zählt Aufrufe geteilt durch das Übliche deines Kanals. Ab dem Dreifachen geht es weiter, sonst ist Schluss. cinemanimationstories hat zwölf Serien angetestet und nur zwei fortgesetzt, beide mit über 2 Mio. Staffeln nach 6 bis 8 Teilen beenden.

## 7. Andere Skills im Vergleich

Nur anhand ihrer Beschreibungen eingeordnet, nicht installiert und nicht auf Sicherheit geprüft:

| Skill | Wofür | Unterschied zu diesem hier |
|---|---|---|
| WinkLore/ricksclips-style-shorts | Ricks-Clips-Look, 2D-Figuren in 3D-Kulissen | näher am 3D-Look, dafür baut Claude jede Kulisse als Code |
| artemnovitckii/claude-animation-skills | 16 Stile | große Auswahl, eher Baukasten |
| maverickmaltin/claude-animate-skills | 6 Skills für Animation | eher Technik als Geschichte |
| Remotion, HyperFrames | allgemeine Video-Bibliotheken | sehr frei, aber jede Szene wird neu programmiert |

Vor dem Installieren fremder Skills immer hineinsehen: Sie führen Befehle auf deinem Rechner aus.

## 8. Vor dem Posten

- **Kennzeichnung:** TikTok verlangt das KI-Label für realistisch wirkende Bilder, Videos und Stimmen. Im Zweifel einschalten.
- **Geld (Creator Rewards):** ab 18, 10.000 Follower, 100.000 Aufrufe in 30 Tagen, Videos ab 1 Minute, eigenes Material. Deutschland ist dabei.
- **Stimme:** Voreingestellt ist die kostenlose Microsoft-Stimme über das inoffizielle Programm edge-tts. Für einen Kanal, der Geld verdient, ist eine lizenzierte Stimme sicherer, zum Beispiel ElevenLabs mit `stimme: eleven VOICE_ID`. Dieser Weg ist eingebaut, aber ungetestet.
- **Fakten:** Zahlen nur mit `quelle:`. Falsche Gesundheitstipps kosten Reichweite und Vertrauen.

## 9. Grenzen

- Der Look ist gezeichnetes Papier, Comic, Skizze, Neon, Pixel oder VHS. 3D-Kulissen und fotorealistische KI-Videos kann der Skill nicht.
- Viralität lässt sich nicht garantieren. Das Radar zeigt, was bei anderen lief. Ob es bei dir läuft, zeigt nur der Test.
- TikTok und YouTube ändern ihre Seiten öfter. Liefert das Radar nichts mehr, hilft meist `vv einrichten`.
- YouTube-Videos ließen sich in der Cloud nicht zerlegen, nur die Aufrufzahlen lesen. TikTok ging.

## Quellen

[whatif.sim, Machart](https://www.tiktok.com/@whatif.sim/video/7701790220236131597) · [whatif.sim, 3,6 Mio.](https://www.tiktok.com/@whatif.sim/video/7696096160829771021) · [inkwell, 9,9 Mio.](https://www.tiktok.com/@inkwell.dilemmas/video/7697478318781713670) · [cinemanimationstories](https://www.tiktok.com/@cinemanimationstories/video/7716968381672557857) · [tearobloxxxx](https://www.tiktok.com/@tearobloxxxx/video/7720951084147133718) · [3ddamien](https://www.tiktok.com/@3ddamien/video/7716331063080930593) · [Katze, 61,3 Mio.](https://www.tiktok.com/@cuteandchubbycat/video/7619385601472662797) · [Fruit Love Island](https://www.tiktok.com/@ai.cinema021/video/7618714709193215263) · [Ricks Clips](https://www.youtube.com/@RicksClips3000/shorts) · [Zack D. Films](https://www.youtube.com/@zackdfilms/shorts) · [Revid-Jahresindex](https://www.revid.ai/case-studies/tiktok-2026-year-in-review) · [Virlo](https://virlo.ai/data/faceless-content) · [TikTok zu Echtheit und Label](https://www.tiktok.com/safety/en/policies-and-engagement/integrity-authenticity) · [Creator Rewards](https://support.tiktok.com/en/business-and-creator/creator-rewards-program/creator-rewards-program) · [Skill-Doku](https://code.claude.com/docs/en/skills)
