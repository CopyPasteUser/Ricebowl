# Stimmen (alle kostenlos)

Standard: **Phonon** (Gradium, Apache 2.0) und **Kokoro** (Apache 2.0). Beide laufen ohne Grafikkarte auf dem eigenen Rechner, sprechen Englisch und dürfen kommerziell genutzt werden. Beim ersten Mal werden zusammen rund 520 MB Modelle geladen, danach geht alles ohne Internet.

- Erzähler: Trevor (federnd, warm), Russell (treibend, laut), Hugh (nah, weich, britisch), am_michael (sachlich, Doku), Easton (schnell, durchsetzungsstark), Miles (dynamisch)
- Frauen: Zoey (jung), Harper, Delia, Maeve (britisch), af_heart (Kokoro)
- Schauspieler: Old_Mortlake, Azgorath, The_Thing_Under_the_Stairs, Captain_Silas_Blackwater, Fennick_the_Young_Elf, Fairy_Godmother, Master_Aldric, Grub_the_Ogre, Sir_Bramwell, The_Snow_Queen, Morwenna_of_the_Deep, Vyrmathrax_the_Ancient
- Kokoro kennt noch: am_fenrir am_puck am_onyx am_eric am_liam bm_fable bm_daniel af_bella af_nicole af_sarah bf_emma

Lebendig wird es durch die Regie: jede Zeile hat eigene Melodie, Lautstärke und Tempo (`(laut)`, `(leise)` …), `*betonte*` Wörter stechen heraus, und von drei Aufnahmen je Zeile nimmt das Programm die lebendigste, die noch deutlich ist (`TAKES=5 vv video …` sucht gründlicher).

Andere Wege:
- **Eigene Stimme** (klingt am echtesten): ganzen Sprechertext am Stück aufs Handy sprechen, `stimme: datei aufnahme.m4a`. Pausen fallen weg, die Untertitel richten sich nach dem Ton.
- **Online**: `stimme: en-US-BrianMultilingualNeural +10%` (edge-tts, auch für andere Sprachen, z. B. `de-DE-FlorianMultilingualNeural`).
- **Beliebiges Programm**: `stimme: cmd PROGRAMM … {text} … {out}` (schreibt eine WAV-Datei nach {out}).

## Ming-3.0-tts mit NVIDIA-Karte ab 4 GB (hier noch nicht getestet)
Offenes Modell (MIT), das Anweisungen wie „excited, fast, whispering“ versteht. Programm: github.com/0xShug0/audio.cpp bauen, Modell `ming-3.0-tts-0.5b-q8_0.gguf` (1,7 GB) von huggingface.co/audio-cpp/Ming-3.0-TTS-0.5B-GGUF laden. Dann im Kopf:
`stimme: cmd /PFAD/audiocpp_cli --family ming3_tts --task vdes --backend cuda --model /PFAD/ming-3.0-tts-0.5b-q8_0.gguf --request-option language=en --request-option instruct="Excited young man, fast and dramatic." --text {text} --out {out}`
Zuerst eine Folge damit und mit Trevor rendern und den Nutzer vergleichen lassen.
