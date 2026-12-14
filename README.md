# Sound-designer

A Claude Code skill that does the sound design for a finished video. It watches the film frame by frame, decides what deserves
a sound and what stays silent, casts real recorded SFX from your local libraries by what they sound like, places each one on
the measured frame, mixes it under voice and music, checks the result and returns a finished MP4.

No synthesized sound: every effect is a real recording from a library on your machine.

## What's here

| File | Job |
|---|---|
| `SKILL.md` | The workflow Claude follows: watch, idea, spot, measure, cast, check, mix, deliver |
| `references/craft.md` | Taste learned from approved edits, and how to describe a sound so the search finds it |
| `scripts/motion.py` | Measures each on-screen move (start, fastest frame, end, side, size) with OpenCV |
| `scripts/sounds.py` | Indexes the libraries with CLAP, casts candidates per spot, checks cues, logs films and likes/rejections |
| `scripts/fetch_mixkit_sfx.py` | Builds a free Mixkit SFX library on your machine |

## Requirements

- [Claude Code](https://claude.com/claude-code)
- The **real-sfx** skill from [Clipwing/skills](https://github.com/Clipwing/skills), installed at `~/.claude/skills/real-sfx`.
  It is the engine for look, find_moments, mix, verify, critique and review, and it ships the CC0 **uisfx** UI sounds.
- The **earshot** CLI from [Leonxlnx/earshot](https://github.com/Leonxlnx/earshot), installed with `uv tool install`.
  `sounds.py` runs on earshot's Python, which has the CLAP model.
- Python 3 with `opencv-python` and `numpy` (for `motion.py`), and `ffmpeg` on PATH.
- About 1.5 GB of free RAM while indexing.

## Install

```bash
git clone https://github.com/subhamde25/sound-designer-skill ~/.claude/skills/Sound-designer
```

## Sound libraries (not included)

The audio is not in this repo. Mixkit's licence doesn't allow redistributing the files, and personal packs have their own
licences. Build your own:

```bash
python -I ~/.claude/skills/Sound-designer/scripts/fetch_mixkit_sfx.py ~/SFX-Library/mixkit
```

Then index everything (only new files get measured, and you can stop and restart it):

```bash
PY=~/AppData/Roaming/uv/tools/earshot/Scripts/python.exe   # earshot's Python; on macOS/Linux: ~/.local/share/uv/tools/earshot/bin/python
$PY ~/.claude/skills/Sound-designer/scripts/sounds.py index
```

Libraries are set in `LIBS` at the top of `scripts/sounds.py` (`mixkit`, `uisfx`, `sound-pack`, `sound-pack2` under
`~/SFX-Library/`). A missing folder is skipped. Add your own pack there, and add it to `FREE` only if its licence allows
client and paid work. `index` writes `data/` (embeddings and a list of units), which is machine-specific and git-ignored.

## Use

In Claude Code, type `/Sound-designer` with a video, or ask it to add or fix the SFX on an edit. In `client` mode it uses only
free-licence sounds (Mixkit, uisfx). `all` mode adds your other packs.

## Licence of the sounds you use

Check each library's licence before you publish a film. Mixkit: free for commercial use, no attribution, no reselling or
redistributing the files on their own ([mixkit.co/license](https://mixkit.co/license)). uisfx: CC0.
