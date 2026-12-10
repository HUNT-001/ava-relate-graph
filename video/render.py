"""Render the demo video: nine scenes drawn on a canvas in headless Chrome, encoded with ffmpeg.

  pip install playwright && playwright install chromium     (and ffmpeg on PATH)
  python video/export_data.py                               (optional: refresh vd.json from the store)
  python video/render.py                                    (all scenes, then joins them)
  python video/render.py grid                               (one scene)

Output: video/ava-relate-graph-demo.mp4 (1920x1080, 30 fps, silent, captions burned in). CHROME=/path to use an installed Chrome.
"""
import base64, os, subprocess, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ORDER = ["title", "ava", "graph", "grid", "brief", "blast", "agent", "results", "close"]
# "agent" is spliced from a real screen recording (video/agent-session.mp4): see docs/DEMO.md


def build_page():
    html = ('<!doctype html><meta charset=utf-8><body style="margin:0;background:#060A16"><canvas id=c></canvas>'
            f'<script>const DATA={(HERE / "vd.json").read_text()};</script>'
            f'<script>{(HERE / "lib.js").read_text()}</script><script>{(HERE / "scenes.js").read_text()}</script>')
    (HERE / "index.html").write_text(html)


def render(names):
    (HERE / "scenes").mkdir(exist_ok=True)
    build_page()
    with sync_playwright() as p:
        kw = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
        b = p.chromium.launch(args=["--no-sandbox", "--disable-gpu"], **kw)
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto((HERE / "index.html").as_uri()); pg.wait_for_timeout(500)
        pg.evaluate("Promise.all([400,500,600,700,800].map(w=>document.fonts.load(w+' 40px Inter')))")
        for n in names:
            frames = round(pg.evaluate(f"SC['{n}'].dur") * 30)
            tmp = HERE / "scenes" / f"{n}.tmp.mp4"
            ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", "30", "-c:v", "mjpeg", "-i", "-",
                                   "-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", "30", str(tmp)], stdin=subprocess.PIPE)
            t0 = time.time()
            for i in range(frames):
                ff.stdin.write(base64.b64decode(pg.evaluate(f"frame('{n}',{i / 30})")))
            ff.stdin.close()
            if ff.wait() == 0:
                os.replace(tmp, HERE / "scenes" / f"{n}.mp4")
            print(n, frames, "frames", round(time.time() - t0, 1), "s", flush=True)
        b.close()
    if errs:
        sys.exit("JS errors: " + "; ".join(errs[:3]))


def join():
    lst = HERE / "scenes" / "list.txt"
    lst.write_text("".join(f"file '{n}.mp4'\n" for n in ORDER))
    out = HERE / "ava-relate-graph-demo.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)], check=True)
    print("wrote", out)


if __name__ == "__main__":
    names = sys.argv[1:] or ORDER
    render(names)
    if not sys.argv[1:]:
        join()
