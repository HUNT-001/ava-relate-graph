"""Make the voice-over lines for the demo video, one mp3 per scene, with Microsoft's neural voices (edge-tts).

  pip install edge-tts
  python scripts/narrate.py                 (writes video/vo/00.mp3 ... 08.mp3)
  python scripts/narrate.py --voice en-US-GuyNeural --rate=-5%
"""
import argparse, asyncio
from pathlib import Path

import edge_tts

LINES = [
    "This is ava-relate-graph: a Relate graph of chip-verification runs.",
    "A chip is designed in code before it is built. AVA runs a program on the design and on a trusted reference, and stops at the first difference with a bug report.",
    "Every run, report, mismatch, issue and pull request is a node in one Relate graph. One root cause is one signature, so “same bug?” is one hop, linked to its issue and the PR that closed it.",
    "Twelve nights, ten bugs. Each bar is one bug on one night; height is mismatches. Grey bars have an issue, amber have none, and red are failing after their issue was closed. That is mulh, back on night ten.",
    "Every morning, one command writes a page: what changed, what is broken, and what nobody has filed.",
    "Ibex’s module tree is in the graph too. A fix in the multiplier block changes what its parent sees, so six of the ten bugs need a re-check and four do not. SQLite gives the same rows with recursive queries; the graph just says it shorter.",
    "A coding agent asks the graph instead of reading three hundred and eighty-four files: read-only Cypher, plus one guarded writer.",
    "Against faults I injected, precision and recall are one. On hard questions, an agent finishes seventeen of eighteen with the graph and eight from raw files, within an eight-turn budget. A SQLite copy scores eighteen, and on real history the differences are not significant. I report that anyway.",
    "The limits are on screen. The code and data are in the repo, under MIT.",
]


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--voice", default="en-US-AndrewNeural")
    ap.add_argument("--rate", default="+0%")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "video" / "vo"))
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    for i, text in enumerate(LINES):
        await edge_tts.Communicate(text, a.voice, rate=a.rate).save(str(out / f"{i:02d}.mp3"))
        print(f"{i:02d}.mp3", len(text.split()), "words", flush=True)


asyncio.run(main())
