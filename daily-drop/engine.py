"""Daily Drop engine: finds footage, builds the cut, renders it, and makes the extras.

Only needs Python 3.9+ and ffmpeg (on PATH, or from `pip install imageio-ffmpeg`). Captions are optional and
switch on when `faster-whisper` is installed.
"""
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
STATE_FILE = DATA / "state.json"
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mxf", ".mts", ".avi", ".mkv"}

DEFAULT_RULES = {
    "silence_db": -35,        # quieter than this = you're not talking
    "min_handson": 4.0,       # quiet for this long = hands-on work (gets sped up)
    "max_pause": 0.9,         # pauses longer than this inside talking get jump-cut
    "min_talk": 0.5,          # ignore sound blips shorter than this
    "speed_short": 4,         # hands-on under 20s
    "speed_medium": 6,        # hands-on 20-60s
    "speed_long": 8,          # hands-on over 60s
    "music_under_talk": 0.06,
    "music_under_handson": 0.45,
    "short_seconds": 30,
    "labels": {               # words you type in Find footage -> what to look for in file/folder names
        "hair": ["hair", "wig", "braid", "install"],
        "makeup": ["makeup", "grwm", "beauty"],
        "vlog": ["vlog", "day"],
    },
}
DEFAULT_SETTINGS = {
    "library": str(ROOT / "library"),
    "music_path": "",
    "platforms": {p: {"connected": False} for p in
                  ["YouTube", "YouTube Shorts", "Instagram", "Facebook", "TikTok", "Lemon8"]},
    "post_hour": 18,
}
EDIT_STEPS = [
    ("copies", "Make editing copies", "Small, fast copies of every clip"),
    ("listen", "Listen & watch", "Hears where you talk and where you work"),
    ("find", "Find talking & hands-on parts", "Talking stays, dead air goes"),
    ("cutlist", "Build the cutlist", "Talking at 1x, hands-on sped up 4-8x"),
    ("rough", "Render rough cut", "Proxy quality for your review"),
    ("music", "Music & mix", "Placeholder music, dips under talking"),
    ("captions", "Captions", "Words on screen from what you said"),
    ("notes", "Watch it and leave notes", "Take things out, put things back"),
    ("final", "Final 4K", "From the original clips"),
]



def _find_ffmpeg():
    """Uses ffmpeg from the system if it's there, otherwise the copy that comes with imageio-ffmpeg."""
    if os.environ.get("DAILY_DROP_FFMPEG"):
        return os.environ["DAILY_DROP_FFMPEG"]
    if shutil.which("ffmpeg"):
        return "ffmpeg"
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


FF = _find_ffmpeg()
_lock = threading.RLock()
_state = None
_worker = None


# ---------------------------------------------------------------- state
def state():
    global _state
    with _lock:
        if _state is None:
            if STATE_FILE.exists():
                _state = json.loads(STATE_FILE.read_text())
            else:
                _state = {"projects": {}, "calendar": [], "current": None}
            _state.setdefault("rules", {})
            _state.setdefault("settings", {})
            for k, v in DEFAULT_RULES.items():
                _state["rules"].setdefault(k, v)
            for k, v in DEFAULT_SETTINGS.items():
                _state["settings"].setdefault(k, v)
            for p in _state["projects"].values():   # nothing survives a restart mid-edit
                if p["edit"].get("running"):
                    p["edit"]["running"] = False
                    p["edit"]["status"] = "Stopped when the engine restarted - press Re-render rough cut"
        return _state


def save():
    with _lock:
        DATA.mkdir(exist_ok=True)
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_state, indent=1))
        tmp.replace(STATE_FILE)


def library():
    p = Path(state()["settings"]["library"]).expanduser()
    p.mkdir(parents=True, exist_ok=True)
    return p


def run(cmd, **kw):
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)


def ffmpeg(args):
    r = run([FF, "-hide_banner", "-loglevel", "error", "-y", *args])
    if r.returncode:
        raise RuntimeError("ffmpeg failed: " + r.stderr.strip()[-600:])


def probe(path):
    """Length, size and whether there's sound, read from ffmpeg itself (no ffprobe needed)."""
    err = run([FF, "-hide_banner", "-i", path]).stderr
    d = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    v = re.search(r"Video:.*?\b(\d{2,5})x(\d{2,5})\b", err)
    if not d or not v:
        return None
    return {"duration": int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3]), "w": int(v[1]), "h": int(v[2]),
            "has_audio": "Audio:" in err}


def fmt(sec):
    sec = int(round(sec))
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# ---------------------------------------------------------------- find footage
def find_footage(source, keyword="", date_from="", date_to=""):
    src = Path(source).expanduser()
    if not src.is_dir():
        raise ValueError(f"Can't see a folder or card at {source}")
    labels = state()["rules"]["labels"]
    words = [w for w in re.split(r"\W+", keyword.lower()) if w]
    needles = set(words)
    for w in words:
        needles.update(labels.get(w, []))
    d0 = dt.date.fromisoformat(date_from) if date_from else None
    d1 = dt.date.fromisoformat(date_to) if date_to else None
    found = []
    for dirpath, _, files in os.walk(src):
        for f in files:
            p = Path(dirpath) / f
            if p.suffix.lower() not in VIDEO_EXT or f.startswith("."):
                continue
            filmed = dt.datetime.fromtimestamp(p.stat().st_mtime)
            if (d0 and filmed.date() < d0) or (d1 and filmed.date() > d1):
                continue
            hay = str(p.relative_to(src)).lower()
            found.append({"path": str(p), "name": p.stem, "filmed": filmed.isoformat(timespec="seconds"),
                          "size": p.stat().st_size, "match": bool(needles) and any(n in hay for n in needles)})
    found.sort(key=lambda c: (c["filmed"], c["name"]))
    found = found[:400]
    for c in found:
        info = probe(c["path"]) or {}
        c["duration"] = info.get("duration", 0)
    # File names on a camera card rarely say what was filmed, so when nothing
    # matches by name, the date range is what decides.
    by_name = any(c["match"] for c in found)
    for c in found:
        c["picked"] = c["match"] if by_name else True
    return {"clips": found, "matched_by": "name" if by_name else "date",
            "total": sum(c["duration"] for c in found if c["picked"])}


def create_project(title, paths):
    st = state()
    pid = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "project"
    base, n = pid, 2
    while pid in st["projects"]:
        pid, n = f"{base}-{n}", n + 1
    pdir = library() / pid
    (pdir / "raw").mkdir(parents=True)
    clips = []
    for src in paths:
        src = Path(src)
        dst = pdir / "raw" / src.name
        shutil.copy2(src, dst)                      # "uploads it": copies off the card, keeps dates
        info = probe(dst)
        if not info:
            continue
        clips.append({"name": src.stem, "raw": str(dst), "duration": info["duration"], "w": info["w"],
                      "h": info["h"], "has_audio": info["has_audio"],
                      "filmed": dt.datetime.fromtimestamp(src.stat().st_mtime).isoformat(timespec="seconds")})
    clips.sort(key=lambda c: (c["filmed"], c["name"]))
    proj = {"id": pid, "title": title, "created": dt.datetime.now().isoformat(timespec="seconds"),
            "clips": clips, "steps": [], "products": [], "caption": "", "notes": [], "pieces": [], "vo": [],
            "captions": [], "outputs": {}, "edit": new_edit()}
    with _lock:
        st["projects"][pid] = proj
        st["current"] = pid
        save()
    return proj


def new_edit():
    return {"running": False, "status": "Ready", "step": -1, "piece_i": 0, "piece_n": 0,
            "steps": [{"key": k, "label": l, "sub": s, "state": "todo"} for k, l, s in EDIT_STEPS]}


# ---------------------------------------------------------------- the edit
def start_edit(pid, final=False):
    global _worker
    p = state()["projects"][pid]
    if _worker and _worker.is_alive():
        raise ValueError("The engine is already editing - let it finish first")
    p["edit"]["running"] = True
    _worker = threading.Thread(target=_edit_safely, args=(p, final), daemon=True)
    _worker.start()


def _edit_safely(p, final):
    try:
        (_render_final if final else _edit)(p)
    except Exception as e:  # show the reason in the edit room instead of dying silently
        p["edit"]["status"] = f"Stopped: {e}"
        for s in p["edit"]["steps"]:
            if s["state"] == "doing":
                s["state"] = "error"
    finally:
        p["edit"]["running"] = False
        save()


def _step(p, key, status=None):
    e = p["edit"]
    for i, s in enumerate(e["steps"]):
        if s["key"] == key:
            s["state"], e["step"] = "doing", i
        elif s["state"] == "doing":
            s["state"] = "done"
    if status:
        e["status"] = status
    save()


def _edit(p):
    pdir = library() / p["id"]
    rules = state()["rules"]
    e = p["edit"]
    for s in e["steps"]:
        s["state"] = "todo"
    reuse = bool(p["pieces"])           # re-render after notes keeps your cutlist and your choices

    _step(p, "copies")
    (pdir / "proxy").mkdir(exist_ok=True)
    for i, c in enumerate(p["clips"]):
        c["proxy"] = str(pdir / "proxy" / (c["name"] + ".mp4"))
        e["status"] = f"Copying {c['name']} · clip {i + 1} of {len(p['clips'])}"
        if not Path(c["proxy"]).exists():
            a = [] if c["has_audio"] else ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-shortest"]
            ffmpeg(["-i", c["raw"], *a, "-vf", "scale=-2:360,fps=30", "-c:v", "libx264", "-preset", "ultrafast",
                    "-crf", "30", "-c:a", "aac", "-ar", "44100", "-ac", "2", c["proxy"]])

    _step(p, "listen")
    for i, c in enumerate(p["clips"]):
        e["status"] = f"Listening to {c['name']} · clip {i + 1} of {len(p['clips'])}"
        if "quiet" not in c or c.get("quiet_db") != rules["silence_db"]:
            r = run([FF, "-hide_banner", "-i", c["proxy"], "-af",
                     f"silencedetect=noise={rules['silence_db']}dB:d=0.4", "-f", "null", "-"])
            starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
            ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
            ends += [c["duration"]] * (len(starts) - len(ends))
            c["quiet"], c["quiet_db"] = [list(x) for x in zip(starts, ends)], rules["silence_db"]

    if not reuse:
        _step(p, "find", "Finding where you talk and where your hands are busy")
        p["pieces"] = _find_pieces(p, rules)
        _step(p, "cutlist", "Building the cutlist")
        _assign_steps(p)
    _layout(p)
    for k in ("find", "cutlist"):
        next(s for s in e["steps"] if s["key"] == k)["state"] = "done"

    _step(p, "rough")
    rough = _render(p, pdir, "proxy")
    _step(p, "music", "Laying music under the hands-on parts")
    p["outputs"]["rough"] = _mix(p, pdir, rough, "rough.mp4")
    _step(p, "captions", "Writing captions")
    _captions(p, pdir, rough)
    e["status"] = "Making Shorts & Reels and covers"
    _extras(p, pdir, p["outputs"]["rough"])
    _plan_calendar(p)
    _step(p, "notes", "Rough cut is ready - watch it and leave notes")
    p["caption"] = p["caption"] or build_caption(p)


def _find_pieces(p, rules):
    pieces = []
    for c in p["clips"]:
        t, dur = 0.0, c["duration"]
        spans = []                                   # (start, end, is_quiet)
        for a, b in c.get("quiet", []):
            if a - t > 0:
                spans.append((t, a, False))
            spans.append((a, min(b, dur), True))
            t = b
        if dur - t > 0.05:
            spans.append((t, dur, False))
        talk = None
        for a, b, quiet in spans:
            d = b - a
            if quiet and d >= rules["min_handson"]:
                talk = None
                speed = rules["speed_short"] if d < 20 else rules["speed_medium"] if d < 60 else rules["speed_long"]
                pieces.append({"clip": c["name"], "a": round(a, 2), "b": round(b, 2), "kind": "hands", "speed": speed})
            elif quiet and d > rules["max_pause"]:
                talk = None                           # long pause: jump cut
            elif quiet:
                if talk:
                    talk["b"] = round(b, 2)           # short breath stays in
            elif talk:
                talk["b"] = round(b, 2)
            elif d >= rules["min_talk"]:
                last = pieces[-1]["b"] if pieces and pieces[-1]["clip"] == c["name"] else 0
                talk = {"clip": c["name"], "a": round(max(last, a - 0.12), 2), "b": round(b, 2), "kind": "talk", "speed": 1}
                pieces.append(talk)
    for i, x in enumerate(pieces):
        x["id"], x["keep"] = i, True
    return pieces


def _assign_steps(p):
    hands = [x for x in p["pieces"] if x["kind"] == "hands"]
    names = [s for s in p["steps"] if s.strip()]
    n = len(names) or min(13, sum(1 for x in hands if x["b"] - x["a"] >= 20) or len(hands))
    chosen = sorted(sorted(hands, key=lambda x: x["a"] - x["b"])[:n], key=lambda x: x["id"])
    for x in p["pieces"]:
        x.pop("card", None)
    for i, x in enumerate(chosen):
        x["card"] = [f"STEP {i + 1}", names[i].upper() if i < len(names) else ""]


def _layout(p):
    """Works out where every kept piece lands in the finished video."""
    t, vo, n = 0.0, [], 0
    step = "the intro"
    for x in p["pieces"]:
        x["out"] = round((x["b"] - x["a"]) / x["speed"], 2)
        if not x["keep"]:
            x["t"] = None
            continue
        x["t"] = round(t, 2)
        if x.get("card"):
            step = " - ".join(s for s in x["card"] if s)
        if x["kind"] == "hands" and x["out"] >= 2.5:
            n += 1
            x["vo"] = f"VO{n:02d}"
            vo.append({"id": x["vo"], "t": x["t"], "len": x["out"], "clip": x["clip"], "speed": x["speed"],
                       "say": f"Say what you're doing in {step} - about {max(1, int(x['out'] * 2.3))} words fit"})
        else:
            x.pop("vo", None)
        t += x["out"]
    p["vo"], p["length"] = vo, round(t, 2)
    p["raw_length"] = round(sum(c["duration"] for c in p["clips"]), 2)


QUALITY = {"proxy": dict(w=640, h=360, preset="veryfast", crf="26", src="proxy"),
           "final": dict(w=3840, h=2160, preset="medium", crf="18", src="raw")}


def _render(p, pdir, quality):
    q, e = QUALITY[quality], p["edit"]
    clips = {c["name"]: c for c in p["clips"]}
    out_dir = pdir / ("pieces_" + quality)
    out_dir.mkdir(exist_ok=True)
    kept = [x for x in p["pieces"] if x["keep"]]
    e["piece_n"], files = len(kept), []
    for i, x in enumerate(kept):
        c = clips[x["clip"]]
        e["piece_i"], e["cut_t"] = i + 1, x["t"]
        e["status"] = (f"Cutting {x['clip']} · keeping your talking at 1x" if x["kind"] == "talk"
                       else f"Speeding up {x['clip']} {x['speed']}x") + f" · piece {i + 1} of {len(kept)}"
        key = hashlib.md5(json.dumps([x["clip"], x["a"], x["b"], x["speed"], x.get("card"), quality]).encode()).hexdigest()[:12]
        f = out_dir / f"{key}.mp4"
        files.append(f)
        if f.exists():
            continue
        d = x["b"] - x["a"]
        vf = (f"setpts=PTS/{x['speed']}," if x["speed"] != 1 else "") + \
            f"fps=30,scale={q['w']}:{q['h']}:force_original_aspect_ratio=decrease,pad={q['w']}:{q['h']}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p"
        silent = x["kind"] == "hands" or not c["has_audio"] and quality == "final"
        ins = ["-ss", x["a"], "-t", d, "-i", c[q["src"]]]
        if silent:
            ins += ["-f", "lavfi", "-t", x["out"], "-i", "anullsrc=r=44100:cl=stereo"]
        tail = ["-map", "0:v", "-map", "1:a" if silent else "0:a", "-t", x["out"], "-c:v", "libx264", "-preset", q["preset"],
                "-crf", q["crf"], "-c:a", "aac", "-ar", "44100", "-ac", "2", "-video_track_timescale", "30000", f]
        try:
            ffmpeg([*ins, "-vf", vf + _card(x.get("card")), *tail])
        except RuntimeError:
            if not x.get("card"):
                raise
            ffmpeg([*ins, "-vf", vf, *tail])          # this ffmpeg can't draw text: render without the card
    lst = pdir / f"{quality}.txt"
    lst.write_text("".join(f"file '{f}'\n" for f in files))
    out = pdir / f"{quality}_nomusic.mp4"
    e["status"] = "Joining the pieces"
    ffmpeg(["-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out])
    return out


def _card(card):
    if not card:
        return ""
    clean = lambda s: re.sub(r"[^A-Za-z0-9 &\-!?.]", "", s)
    box = "fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=18:x=(w-text_w)/2:enable='lt(t,3)'"
    out = f",drawtext=text='{clean(card[0])}':fontsize=h/14:y=h*0.36:{box}"
    if card[1]:
        out += f",drawtext=text='{clean(card[1])}':fontsize=h/9:y=h*0.47:{box}"
    return out


def _mix(p, pdir, video, name):
    rules, total = state()["rules"], max(p["length"], 0.5)
    talk = [(x["t"], x["t"] + x["out"]) for x in p["pieces"] if x["keep"] and x["kind"] == "talk"]
    merged = []
    for a, b in talk:
        if merged and a - merged[-1][1] < 0.05:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    expr = "+".join(f"between(t,{a:.2f},{b:.2f})" for a, b in merged) or "0"
    vol = f"volume='if({expr},{rules['music_under_talk']},{rules['music_under_handson']})':eval=frame"
    music = state()["settings"].get("music_path") or ""
    if music and Path(music).expanduser().exists():
        src, p["music"] = ["-stream_loop", "-1", "-i", Path(music).expanduser()], Path(music).name
    else:
        bed = "0.10*sin(2*PI*220*t)+0.08*sin(2*PI*277.18*t)+0.08*sin(2*PI*329.63*t)+0.05*sin(2*PI*110*t)"
        src, p["music"] = ["-f", "lavfi", "-i", f"aevalsrc='{bed}':s=44100:d={total:.2f}"], "placeholder bed"
    out = pdir / name
    ffmpeg(["-i", video, *src, "-filter_complex",
            f"[1:a]aformat=channel_layouts=stereo,tremolo=f=0.5:d=0.4,{vol}[m];[0:a][m]amix=inputs=2:duration=first:normalize=0[a]",
            "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-t", f"{total:.2f}", out])
    return str(out)


def _captions(p, pdir, video):
    step = next(s for s in p["edit"]["steps"] if s["key"] == "captions")
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        p["captions"] = []
        step["sub"] = "Off - run: pip install faster-whisper"
        return
    try:
        wav = pdir / "speech.wav"
        ffmpeg(["-i", video, "-vn", "-ac", "1", "-ar", "16000", wav])
        segs, _ = WhisperModel("base.en", compute_type="int8").transcribe(str(wav), vad_filter=True)
        p["captions"] = [{"a": round(s.start, 2), "b": round(s.end, 2), "text": s.text.strip()} for s in segs]
    except Exception as err:
        p["captions"] = []
        step["sub"] = f"Couldn't caption this time: {str(err)[:80]}"
        return
    ts = lambda t: f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{int(t % 60):02d},{int(t % 1 * 1000):03d}"
    (pdir / "captions.srt").write_text("".join(
        f"{i + 1}\n{ts(c['a'])} --> {ts(c['b'])}\n{c['text']}\n\n" for i, c in enumerate(p["captions"])))
    p["outputs"]["srt"] = str(pdir / "captions.srt")
    step["sub"] = f"{len(p['captions'])} lines"


def _extras(p, pdir, video):
    """Shorts/Reels (vertical) and cover images, cut from the finished video."""
    rules = state()["rules"]
    for d in ("shorts", "covers"):
        shutil.rmtree(pdir / d, ignore_errors=True)
        (pdir / d).mkdir()
    cards = [x for x in p["pieces"] if x["keep"] and x.get("card")]
    starts = [x["t"] for x in cards] or [0.0]
    pick = [starts[i] for i in sorted({0, len(starts) // 2, len(starts) - 1})]
    shorts = []
    for i, t in enumerate(pick):
        length = min(rules["short_seconds"], p["length"] - t)
        if length < 3:
            continue
        f = pdir / "shorts" / f"short_{i + 1:02d}.mp4"
        ffmpeg(["-ss", t, "-t", length, "-i", video, "-vf", "crop=ih*9/16:ih,scale=1080:1920,setsar=1",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", f])
        shorts.append({"file": str(f), "from": t, "len": round(length, 1)})
    covers = []
    title = re.sub(r"[^A-Za-z0-9 &\-!?.]", "", p["title"].split("(")[0].strip().upper())
    for i, frac in enumerate((0.2, 0.5, 0.8)):
        f = pdir / "covers" / f"cover_{i + 1}.jpg"
        base = ["-ss", p["length"] * frac, "-i", video, "-frames:v", "1"]
        text = (f",drawtext=text='{title}':fontcolor=white:fontsize=h/9:x=(w-text_w)/2:y=h*0.72:"
                "box=1:boxcolor=black@0.65:boxborderw=24")
        try:
            ffmpeg([*base, "-vf", "scale=1280:720" + text, f])
        except RuntimeError:
            ffmpeg([*base, "-vf", "scale=1280:720", f])
        covers.append(str(f))
    p["outputs"]["shorts"], p["outputs"]["covers"] = shorts, covers


def _plan_calendar(p):
    st = state()
    st["calendar"] = [c for c in st["calendar"] if c["project"] != p["id"] or c["status"] == "posted"]
    day = dt.date.today() + dt.timedelta(days=1)
    hour = st["settings"]["post_hour"]
    plan = [("YouTube", "Long-form video", 0)]
    for i, _ in enumerate(p["outputs"].get("shorts", [])):
        for plat in ("YouTube Shorts", "Instagram", "Facebook", "TikTok", "Lemon8"):
            plan.append((plat, f"Short {i + 1}", i + 1))
    for plat, what, offset in plan:
        ok = st["settings"]["platforms"].get(plat, {}).get("connected")
        st["calendar"].append({"id": hashlib.md5(f"{p['id']}{plat}{what}".encode()).hexdigest()[:8], "project": p["id"],
                               "title": p["title"], "platform": plat, "what": what,
                               "when": f"{day + dt.timedelta(days=offset)}T{hour:02d}:00",
                               "status": "scheduled" if ok else "needs connection"})


def _render_final(p):
    pdir = library() / p["id"]
    _layout(p)
    _step(p, "final")
    video = _render(p, pdir, "final")
    p["edit"]["status"] = "Mixing the final"
    p["outputs"]["final"] = _mix(p, pdir, video, "final_4k.mp4")
    _extras(p, pdir, p["outputs"]["final"])
    for s in p["edit"]["steps"]:
        s["state"] = "done"
    p["edit"]["status"] = "Final 4K is done"


# ---------------------------------------------------------------- words
def build_caption(p):
    title = p["title"].split("(")[0].strip()
    lines = [title, ""]
    if p["products"]:
        lines += ["What I used:"] + [f"• {x}" for x in p["products"]] + [""]
    cards = [x for x in p["pieces"] if x.get("keep") and x.get("card") and x.get("t") is not None]
    if cards:
        lines += ["Chapters:", "0:00 Intro"] + [
            f"{fmt(x['t'])} {x['card'][0].title()}" + (f" - {x['card'][1].title()}" if x["card"][1] else "")
            for x in cards if x["t"] >= 1] + [""]
    tags = [w for w in re.findall(r"[a-z]+", title.lower()) if len(w) > 2][:5]
    lines.append(" ".join("#" + t for t in dict.fromkeys(tags + ["tutorial"])))
    return "\n".join(lines)


def stats():
    st = state()
    ps = list(st["projects"].values())
    raw = sum(p.get("raw_length", sum(c["duration"] for c in p["clips"])) for p in ps)
    return {"videos": len(ps), "clips": sum(len(p["clips"]) for p in ps), "raw": raw,
            "kept": sum(p.get("length", 0) for p in ps),
            "shorts": sum(len(p["outputs"].get("shorts", [])) for p in ps),
            "covers": sum(len(p["outputs"].get("covers", [])) for p in ps),
            "scheduled": len(st["calendar"]),
            "finals": sum(1 for p in ps if p["outputs"].get("final"))}
