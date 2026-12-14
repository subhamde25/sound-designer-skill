#!/usr/bin/env python3
"""Cast real sounds for a film: search every installed SFX by what it SOUNDS like, shape it to the move, avoid repeats.

Run with earshot's Python (it holds the CLAP model, the numbers and the cache):
  PY=~/AppData/Roaming/uv/tools/earshot/Scripts/python.exe

  $PY sounds.py index                      # measure new files (resumable; first run takes a while)
  $PY sounds.py cast work/spots.json       # candidates for every spot + work/cues.json for real-sfx mix.py
  $PY sounds.py find "a thick paper card sliding on a desk" --job move --len 0.4 [--use client]
  $PY sounds.py check work/cues.json       # licence, repeats, swells, chopped endings, density
  $PY sounds.py log work/cues.json --film "Name"         # remember what this film used
  $PY sounds.py taste reject ID --why "sounds reversed"  # or: taste like ID
  $PY sounds.py selftest
"""
import argparse
import datetime
import gc
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

SR = 48000
HOP = 240                                                  # 5 ms
DATA = Path(__file__).resolve().parent.parent / "data"
UISFX = Path.home() / ".claude/skills/real-sfx/vendor/node_modules/uisfx/sounds"
LIBS = {"mixkit": Path.home() / "SFX-Library/mixkit", "uisfx": UISFX, "sound-pack": Path.home() / "SFX-Library/sound-pack",
        "sound-pack2": Path.home() / "SFX-Library/sound-pack2"}
FREE = {"mixkit", "uisfx"}                                 # cleared for client and paid work
SKIP = re.compile(r"[\\/]Randoms[\\/]Viral[\\/]|[\\/]\._", re.I)        # swearing and slurs; macOS stubs
EXT = {".mp3", ".wav", ".aac", ".m4a", ".ogg", ".flac", ".aif", ".aiff"}

# job: (role for mix.py, shortest, longest, slowest rise to the peak, seconds kept before the peak, anchor)
JOBS = {"tap": ("ui", .02, .7, .07, .03, "peak"), "hit": ("hit", .05, 3.0, .12, .04, "peak"),
        "move": ("whoosh", .10, 1.0, .5, .25, "peak"), "texture": ("foley", .25, 60, 9, 0, "start"),
        "tone": ("chime", .08, 2.5, .12, .03, "peak"), "build": ("riser", .5, 8, 99, 4, "peak"),
        "bed": ("ambience", 5, 999, 99, 0, "start")}
WEIGHT = {"main": 0.0, "support": -4.0, "detail": -8.0}
NAME_W = .5    # file name's meaning next to the sound: 0 let punches cast as swishes, 1 trusts names over ears (A/B 2026-12-13)


def jload(p, default):
    return json.loads(p.read_text(encoding="utf-8-sig")) if p.exists() else default


def jsave(p, d):
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


# ------------------------------------------------------------------------------------------------ measuring
def decode(p, seconds=60):
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-t", str(seconds), "-i", str(p), "-vn", "-ac", "1", "-ar",
                        str(SR), "-f", "f32le", "-"], capture_output=True)
    return None if r.returncode else np.frombuffer(r.stdout, np.float32)    # None: ffmpeg failed (often low RAM), not a dead file


def envelope(x):
    n = len(x) // HOP
    return 20 * np.log10(np.sqrt((x[:n * HOP].reshape(n, HOP) ** 2).mean(axis=1)) + 1e-7) if n else np.zeros(0)


def facts(x, start, length, at_end):
    """hit = loudest 20 ms, rise = time from 20 dB under the peak up to 3 dB under it, both inside this piece"""
    s = x[int(start * SR):int((start + length) * SR)]
    e = envelope(s)
    if len(e) < 2:
        return None
    e4 = np.convolve(10 ** (e / 10), np.ones(4) / 4, "same") if len(e) >= 4 else 10 ** (e / 10)
    k = int(e4.argmax())
    top = 10 * np.log10(e4[k] + 1e-12)
    up = np.nonzero(e[:k + 1] > top - 20)[0]
    near = np.nonzero(e[:k + 1] > top - 3)[0]
    a, b = (int(up[0]) if len(up) else k), (int(near[0]) if len(near) else k)
    w = s[max(0, k * HOP - 4800):k * HOP + 4800]
    f = np.abs(np.fft.rfft(w * np.hanning(len(w)))) ** 2 + 1e-20
    hz = np.fft.rfftfreq(len(w), 1 / SR)
    return {"start": round(start, 3), "len": round(length, 3), "hit": round((k + .5) * HOP / SR, 3),
            "rise": round(max(0, b - a) * HOP / SR, 3), "peak": round(float(20 * np.log10(np.abs(s).max() + 1e-7)), 1),
            "cent": int((f * hz).sum() / f.sum()), "low": round(float(f[hz < 150].sum() / f.sum()), 2),
            "chopped": bool(at_end and e[-3:].mean() > top - 25)}


def pieces(x, most):
    """The whole sound, plus every separate sound inside it when a file holds several (clicks, keys, demo reels)"""
    e = envelope(x)
    if not len(e) or e.max() < -65:
        return []
    lim = max(e.max() - 38, np.percentile(e, 10) + 6 if len(e) > 400 else -200)
    on = np.nonzero(e > min(lim, e.max() - 12))[0]
    runs, a = [], on[0]
    for p, q in zip(on, on[1:]):
        if q - p > 28:                                     # 140 ms of quiet ends a sound
            runs.append((a, p))
            a = q
    runs.append((a, on[-1]))
    span = lambda r: (max(0, r[0] - 1) * HOP / SR, (r[1] - r[0] + 3) * HOP / SR)
    dur = len(x) / SR
    out = [span((runs[0][0], runs[-1][1]))]
    if len(runs) > 1:
        loud = [r for r in runs if r[1] - r[0] >= 3 and e[r[0]:r[1] + 1].max() > e.max() - 24]
        step = max(1, len(loud) / most)
        out += [span(loud[int(i * step)]) for i in range(min(most, len(loud)))]
    got = [facts(x, s, min(n, dur - s), s + n >= dur - .02) for s, n in out]
    return [g for g in got if g]


def index():
    DATA.mkdir(exist_ok=True)
    import torch
    from earshot.models import clap
    units = jload(DATA / "units.json", [])
    vecs = np.load(DATA / "clap.npy") if (DATA / "clap.npy").exists() else np.zeros((0, 512), np.float32)
    assert len(units) == len(vecs), "units.json and clap.npy do not match: delete both and index again"
    dead = jload(DATA / "unreadable.json", [])
    have = {u["path"] for u in units} | set(dead)
    todo = []
    for lib, root in LIBS.items():
        for p in sorted(root.rglob("*")) if root.is_dir() else []:
            if p.suffix.lower() in EXT and p.as_posix() not in have and not SKIP.search(str(p)):
                todo.append((lib, p, p.relative_to(root)))
    print(f"{len(units)} pieces known, {len(todo)} new files", flush=True)
    if not todo:
        return
    model = clap.get()
    model.model.text_model = model.model.text_projection = None     # 8 GB PC: the half that reads text is not needed here
    torch.ao.quantization.quantize_dynamic(model.model, {torch.nn.Linear}, dtype=torch.qint8, inplace=True)     # cosine 0.993 to the full model
    gc.collect()
    torch.set_num_threads(4)
    pool = ThreadPoolExecutor(2)
    fresh = []

    def save():
        nonlocal vecs
        if fresh:
            vecs = np.concatenate([vecs, np.stack(fresh)]).astype(np.float32)
            fresh.clear()
        np.save(DATA / "clap.tmp.npy", vecs)
        os.replace(DATA / "clap.tmp.npy", DATA / "clap.npy")
        jsave(DATA / "units.json", units)
        jsave(DATA / "unreadable.json", dead)

    for k in range(0, len(todo), 8):
        chunk = todo[k:k + 8]
        metas, segs, src = [], [], []
        xs = list(pool.map(lambda c: decode(c[1]), chunk))
        if all(x is None for x in xs):                     # a whole chunk failing is the PC, not the files
            save()
            sys.exit(f"ffmpeg failed on {len(chunk)} files in a row (low RAM?). Saved {len(units)} pieces; "
                     "close other apps and run index again, it resumes.")
        for (lib, p, rel), x in zip(chunk, xs):
            if x is None:
                print(f"skipped for now, ffmpeg failed: {p}", flush=True)     # tried again next run
                continue
            got = pieces(x, 60 if lib == "sound-pack" else 4) if len(x) > 480 else []
            if not got:
                dead.append(p.as_posix())
            for g in got:
                metas.append({"id": len(units) + len(metas), "lib": lib, "path": p.as_posix(),
                              "name": " ".join([*rel.parts[:-1], p.stem]), **g,
                              "free": lib in FREE or p.name.lower().startswith("mixkit")})
                if g is got[0] or len(x) > 4 * SR:          # in a short file the pieces are takes of one sound: one vector
                    segs.append(x[int(g["start"] * SR):int((g["start"] + min(g["len"], 10)) * SR)].copy())
                src.append(len(segs) - 1)
        if segs:
            e = model.embed_audio(segs, batch=4)
            fresh.extend(e[j] for j in src)
            units.extend(metas)
        if k % 80 == 0:
            save()
            print(f"{k + len(chunk)}/{len(todo)} files, {len(units)} pieces", flush=True)
    save()
    print(f"done: {len(units)} pieces from {len({u['path'] for u in units})} files")


# ------------------------------------------------------------------------------------------------ choosing
def family(path):
    """'click_tonal_digital_5.wav' and '..._8.wav' are takes of one sound"""
    p = Path(path)
    return (p.parent.name + "/" + re.sub(r"[\d_()+ -]+$", "", p.stem)).lower()


class Cast:
    def __init__(self):
        if not (DATA / "units.json").exists():
            sys.exit("no index yet: run  sounds.py index")
        self.u = jload(DATA / "units.json", [])
        self.A = np.load(DATA / "clap.npy")
        self.hist = jload(DATA / "history.json", [])
        self.taste = jload(DATA / "taste.json", {"liked": [], "rejected": []})
        from earshot.vocab import Vocab
        self.V = Vocab()
        bank = self.A @ self.V.E.T                          # how any sound scores on hundreds of plain descriptions
        self.mu, self.sd = bank.mean(1), bank.std(1) + 1e-6
        self.recent = {}                                    # family -> how many of the last 6 films used it
        for f in self.hist[-6:]:
            for fam in {family(s) for s in f["sounds"]}:
                self.recent[fam] = self.recent.get(fam, 0) + 1
        self.fam = [family(x["path"]) for x in self.u]
        # what each file is called, as meaning: a dry punch can sound like a card drop, its name says it is not one
        self.N = self.V.embed_text([re.sub(r"[_\-\d()]+", " ", x["name"]).strip() or "sound" for x in self.u])
        self.bad = self._near("rejected")
        self.good = self._near("liked")

    def _near(self, kind):
        """closest match (cosine) of every piece to a sound the user liked or rejected"""
        ids = [i for t in self.taste[kind] for i, x in enumerate(self.u)
               if x["path"] == t["path"] and abs(x["start"] - t.get("start", x["start"])) < .05]
        return (self.A @ self.A[ids].T).max(1) if ids else np.zeros(len(self.u))

    def rank(self, text, job, want=None, use="client", taken=(), prefer_file=None):
        role, lo, hi, rise, lead, _ = JOBS[job]
        q = self.V.embed_text([text])[0]
        z = (self.A @ q - self.mu) / self.sd
        z -= z.mean()
        n = self.N @ q
        z += NAME_W * (n - n.mean()) / (n.std() + 1e-6)
        words = {w for w in re.findall(r"[a-z]{4,}", text.lower())}
        taken = list(taken)
        out = []
        for i, x in enumerate(self.u):
            if use == "client" and not x["free"]:
                continue
            if not lo <= x["len"] <= hi or x["rise"] > rise or self.bad[i] > .93:
                continue
            s = float(z[i])
            s += .25 * min(2, sum(w in x["name"].lower() for w in words))
            s -= 2.0 * max(0, self.bad[i] - .75) / .18      # close cousins of a rejected sound
            s += .5 * max(0, self.good[i] - .75) / .25
            if want:
                s -= .5 * abs(np.log(max(x["len"], .03) / want))
            if x["peak"] < -30:
                s -= .05 * (-30 - x["peak"])                # lifting it would lift its hiss
            if x["chopped"]:
                s -= .4
            s -= .5 * self.recent.get(self.fam[i], 0)       # not the same sounds in every film
            s -= 1.2 * taken.count(self.fam[i])             # nor twice in this one
            if prefer_file == x["path"]:
                s += 4
            out.append((s, i))
        out.sort(reverse=True)
        seen, best = {}, []                                 # at most two pieces of one family in a shortlist
        for s, i in out:
            if seen.get(self.fam[i], 0) < 2:
                seen[self.fam[i]] = seen.get(self.fam[i], 0) + 1
                best.append((s, self.u[i]))
            if len(best) >= 12:
                break
        return best


def line(s, x, c):
    n = c.recent.get(family(x["path"]), 0)
    return (f"    {x['id']:>6}  {s:5.2f}  {x['len']:5.2f}s hit {x['hit']:.2f} rise {x['rise']:.2f} {x['cent']:>5}Hz "
            f"{'free' if x['free'] else 'PAID?'}  {x['lib']}: {x['name'][-64:]}"
            + (f"  [in {n} recent film(s)]" if n else "") + ("  [cut off at its end]" if x["chopped"] else ""))


def cue_for(x, spot, job, nth, gain):
    """Trim the piece to the move: never a swell before the event, never a tail that outlives its reason"""
    role, _, hi, _, lead, anchor = JOBS[job]
    m = spot.get("move") or {}
    moving = bool(m) and not m.get("still")
    t = m[spot.get("on") or ("start" if job == "texture" else "peak")] if moving else spot["t"]
    if abs(t - spot["t"]) > (.6 if spot.get("on") else .15):     # measured something else: trust the eyes
        t, moving = spot["t"], False
    pre, post = min(x["hit"], lead), x["len"] - x["hit"]
    if job == "move" and moving:                            # the air swells and dies with the picture
        pre = min(x["hit"], max(.05, t - m["start"] + .03))
        post = min(post, max(.12, m["end"] - t + .18))
    if spot.get("keep"):                                    # seconds wanted after the hit
        post = min(post, spot["keep"])
    if job in ("texture", "bed"):
        a = x["start"]
        n = min(x["len"], spot.get("keep") or (m["end"] - m["start"] if job == "texture" and moving else x["len"]))
    else:
        a, n = x["start"] + x["hit"] - pre, pre + post
    c = {"t": round(t, 3), "label": spot.get("see", "")[:60], "file": x["path"], "role": spot.get("role") or role,
         "anchor": anchor, "slice": [round(a, 3), round(n, 3)], "gain_db": round(gain, 1), "unit": x["id"],
         "fade_in": .004 if pre < .06 else round(min(.12, pre * .6), 3),
         "fade_out": round(min(.35, max(.02, n * .3)), 3)}
    if abs(m.get("pan", 0)) > .12 and job != "bed":
        c["pan"] = m["pan"]
    if nth:                                                 # people never repeat a sound exactly
        c["pitch"] = [0, .35, -.3, .55, -.5, .2][nth % 6]
        c["gain_db"] = round(c["gain_db"] + [0, -1.2, .6, -.8, .9, -.4][nth % 6], 1)
    for k in ("lowpass", "highpass", "pan", "pitch", "fade_in", "fade_out", "ok"):
        if spot.get(k) is not None:
            c[k] = spot[k]
    return c


def cast(sheet_path, top):
    sheet = json.loads(Path(sheet_path).read_text(encoding="utf-8-sig"))
    use = sheet.get("use", "client")
    c = Cast()
    by_id = {x["id"]: x for x in c.u}
    cues, taken, groups = [], [], {}
    for spot in sorted(sheet["spots"], key=lambda s: s["t"]):
        if not spot.get("sound"):
            print(f"\n{spot['t']:7.2f}  SILENT  {spot.get('see', '')}  ({spot.get('why', 'no reason given')})")
            continue
        made, m = None, spot.get("move") or {}
        for n, part in enumerate([spot, *spot.get("layers", [])]):
            job = part.get("job", "tap")
            if job not in JOBS:
                sys.exit(f"{spot['t']}: job '{job}' is not one of {', '.join(JOBS)}")
            want = part.get("len") or (m["end"] - m["start"] + .15 if job == "move" and m and not m.get("still") else None)
            g = (spot.get("group"), n) if spot.get("group") else None
            nth, home = groups.get(g, (0, None)) if g else (0, None)
            best = c.rank(part["sound"], job, want, use, taken, home)
            if part.get("unit") is not None:
                pick = by_id[part["unit"]]
            elif best:
                pick = best[0][1]
            else:
                print(f"\n{spot['t']:7.2f}  NOTHING FITS  {part['sound']}: describe it differently or leave it silent")
                continue
            if g:
                groups[g] = (nth + 1, pick["path"])
            else:
                taken.append(family(pick["path"]))
            gain = WEIGHT[part.get("weight", spot.get("weight", "support"))] + part.get("gain_db", 0)
            # a layer takes the moment from its spot and its own sound, shape and filters from itself
            src = spot if not n else {**{k: spot[k] for k in ("t", "move", "on", "see", "ok") if k in spot}, **part}
            cue = cue_for(pick, src, job, nth, gain)
            print(f"\n{cue['t']:7.2f}  {'  + layer: ' if n else ''}{spot.get('see', '')}\n         \"{part['sound']}\"  "
                  f"[{job}{', group ' + spot['group'] if g else ''}]  -> {pick['id']}")
            for s, x in best[:top]:
                print(line(s, x, c))
            if made is None:
                made = cue
                cues.append(cue)
            else:
                cue["dt"] = round(cue.pop("t") - made["t"] + part.get("dt", 0), 3)
                made.setdefault("layers", []).append(cue)
    out = Path(sheet_path).with_name("cues.json")
    jsave(out, {"video": sheet["video"], "use": use, "keep_audio": sheet.get("keep_audio", "auto"), "cues": cues})
    print(f"\n{len(cues)} cues -> {out}\nRead the shortlists. To change one: put \"unit\": ID in its spot and cast again.")


# ------------------------------------------------------------------------------------------------ gate + memory
def flat(cues):
    for c in cues:
        yield c
        for l in c.get("layers", []):
            yield {**l, "t": c["t"] + l.get("dt", 0), "label": c.get("label", "")}


def check(path):
    d = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    units = {x["id"]: x for x in jload(DATA / "units.json", [])}
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", d["video"]],
                               capture_output=True, text=True).stdout or 0)
    fails, notes = [], []

    def say(c, m, to=fails):
        to.append(f"{c['t']:7.2f}  {Path(c['file']).name}: {m}")

    used, cues = {}, list(flat(d["cues"]))
    for c in cues:
        x = units.get(c.get("unit"))
        if d.get("use", "client") == "client" and not (x and x["free"]):
            say(c, "not cleared for client work" + (f" (kept: {c['ok']})" if c.get("ok") else ""), notes if c.get("ok") else fails)
        if x is None:
            continue
        a, n = c.get("slice", [x["start"], x["len"]])
        hit = x["start"] + x["hit"] - a
        if c["role"] not in ("riser", "ambience", "foley", "typing") and hit > .45:
            say(c, f"swells {hit:.2f} s before its hit: it will read as a reversed sound")
        end = c["t"] + n - (hit if c.get("anchor") == "peak" else 0)
        if dur and end > dur + .02 and c["role"] != "ambience":
            say(c, f"still ringing {end - dur:.2f} s past the last frame: set \"keep\" shorter or move it")
        if x["chopped"] and a + n >= x["start"] + x["len"] - .02 and c.get("fade_out", 0) < .08:
            say(c, "the recording is cut off at its end: give it fade_out >= 0.08")
        used.setdefault((c["file"], round(a, 2), c.get("pitch", 0)), []).append(c["t"])
    for (f, _, _), ts in used.items():
        if len(ts) > 2:
            fails.append(f"{Path(f).name}: the identical sound {len(ts)} times ({', '.join(f'{t:.2f}' for t in ts)}): "
                         "group the spots, or silence some")
    ts = sorted(c["t"] for c in d["cues"])
    if dur and ts:
        edges = [0, *ts, dur]
        gap = max(zip(edges, edges[1:]), key=lambda p: p[1] - p[0])
        notes.append(f"density {10 * len(ts) / dur:.1f} moments per 10 s, longest gap {gap[1] - gap[0]:.1f} s "
                     f"({gap[0]:.1f}-{gap[1]:.1f}), {len({family(c['file']) for c in cues})} different sounds in {len(cues)} placements")
    print("\n".join([f"FAIL {f}" for f in fails] + [f"note {n}" for n in notes] + ["PASS" if not fails else f"{len(fails)} to fix"]))
    return 1 if fails else 0


def log(path, film):
    d = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    h = [f for f in jload(DATA / "history.json", []) if f["film"] != film]
    h.append({"film": film, "date": datetime.date.today().isoformat(),
              "sounds": sorted({Path(c["file"]).as_posix() for c in flat(d["cues"])})})
    jsave(DATA / "history.json", h)
    print(f"{film}: {len(h[-1]['sounds'])} sounds remembered, {len(h)} film(s) in the history")


def taste(kind, ref, why):
    t = jload(DATA / "taste.json", {"liked": [], "rejected": []})
    x = next((x for x in jload(DATA / "units.json", []) if str(x["id"]) == ref), None)
    if not x:
        sys.exit(f"no sound with id {ref}")
    key = {"like": "liked", "reject": "rejected"}[kind]
    for k in t:
        t[k] = [e for e in t[k] if (e["path"], e.get("start")) != (x["path"], x["start"])]
    t[key].append({"path": x["path"], "start": x["start"], "len": x["len"], "why": why})
    jsave(DATA / "taste.json", t)
    print(f"{key}: {x['name']} ({len(t[key])} in the list)")


def selftest():
    t = np.arange(SR * 2) / SR
    x = np.zeros(SR * 2, np.float32)
    for at in (.3, 1.2):                                    # two knocks in one file
        n = t >= at
        x[n] += (.5 * np.sin(2 * np.pi * 400 * (t[n] - at)) * np.exp(-(t[n] - at) * 30)).astype(np.float32)
    got = pieces(x, 6)
    assert len(got) == 3, got                               # the whole file and both knocks
    assert abs(got[1]["start"] + got[1]["hit"] - .31) < .03 and got[1]["rise"] < .03, got[1]
    swell = (np.sin(2 * np.pi * 300 * t) * (t / 2) ** 3).astype(np.float32)
    assert pieces(swell, 6)[0]["rise"] > JOBS["hit"][3], "a swell must not pass as a hit"
    assert family("a/click_tonal_5.wav") == family("a/click_tonal_8.wav")
    u = {"id": 1, "path": "a.wav", "start": 1.0, "len": 2.0, "hit": .8}
    c = cue_for(u, {"t": 5, "move": {"still": False, "start": 4.9, "peak": 5.0, "end": 5.2, "pan": .4}}, "move", 0, 0)
    assert abs(c["slice"][0] - 1.67) < .01 and abs(c["slice"][1] - .51) < .01 and c["pan"] == .4, c
    assert decode(DATA / "no-such-file.wav") is None, "a failed decode must not look like a silent file"
    print("sounds selftest ok")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("index")
    sp.add_parser("selftest")
    p = sp.add_parser("cast"); p.add_argument("sheet"); p.add_argument("--top", type=int, default=5)
    p = sp.add_parser("find"); p.add_argument("text"); p.add_argument("--job", choices=JOBS, default="tap")
    p.add_argument("--len", type=float); p.add_argument("--use", choices=["client", "all"], default="client")
    p.add_argument("--top", type=int, default=10)
    p = sp.add_parser("check"); p.add_argument("cues")
    p = sp.add_parser("log"); p.add_argument("cues"); p.add_argument("--film", required=True)
    p = sp.add_parser("taste"); p.add_argument("kind", choices=["like", "reject"]); p.add_argument("ref"); p.add_argument("--why", default="")
    a = ap.parse_args()
    if a.cmd == "index":
        index()
    elif a.cmd == "selftest":
        selftest()
    elif a.cmd == "cast":
        cast(a.sheet, a.top)
    elif a.cmd == "find":
        c = Cast()
        for s, x in c.rank(a.text, a.job, a.len, a.use)[:a.top]:
            print(line(s, x, c))
    elif a.cmd == "check":
        sys.exit(check(a.cues))
    elif a.cmd == "log":
        log(a.cues, a.film)
    else:
        taste(a.kind, a.ref, a.why)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
