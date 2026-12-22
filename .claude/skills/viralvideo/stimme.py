# Spricht den Text von stdin mit edge-tts und speichert Ton (.mp3) + Zeitmarken je Wort (.json).
import asyncio, json, os, sys
import edge_tts

PROXY = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")  # nur nötig, wenn der Rechner hinter einem Proxy sitzt


async def main(stimme, tempo, ziel):
    marken = []
    with open(ziel + ".teil", "wb") as f:
        async for x in edge_tts.Communicate(sys.stdin.read(), stimme, rate=tempo, boundary="WordBoundary", proxy=PROXY).stream():
            if x["type"] == "audio":
                f.write(x["data"])
            elif x["type"] == "WordBoundary":
                marken.append([x["text"], x["offset"] / 1e7, x["duration"] / 1e7])
    os.replace(ziel + ".teil", ziel + ".mp3")
    with open(ziel + ".json", "w") as f:
        json.dump(marken, f)


asyncio.run(main(*sys.argv[1:4]))
