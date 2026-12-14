# Craft: this user's taste, and how to describe a sound

## What the approved edits teach

Sources: GrowthX Jewar v2 (kept as final), clinic Reel 1 v3.4 (approved), Dr. Water "Time Out" v3 (approved),
LivoDraft v3 (delivered, its SFX redone after feedback).

| Measured | Value | Use |
|---|---|---|
| Moments with sound | 9.3 per 10 s (GrowthX), 11.7 (clinic) | fast voice-led reel: 8-12. Calm film: 3-6. Long tutorial: 1-3 |
| Pause between moments | median 0.5-0.9 s, longest 2.2-3.6 s | rests are normal |
| Length of one sound | median 0.6 s (GrowthX) | short, trimmed close to the event |
| Variety | GrowthX: 51 sounds, 51 different files | a new sound for every new thing |
| Loudness of the film | -14.0 to -14.8 LUFS, peak under -1 dBTP | the target |
| SFX against the voice (LivoDraft) | main 0 to -2 dB, support -4 to -8, small -9 to -12 | `weight` starts there |

What they share:
- **Foley that tells the story**, not interface noise: brush for a bar that grows, gear lock for 77,000 locks, projector for
  riffling pages, light switch for "lights off", door for "no", crumpled paper for a draft falling apart.
- Short air only where something crosses the screen, its loudest point on the cut.
- Heavy hits are low-passed (500-2200 Hz) under a voice: weight without smack.
- Each file starts just before its own hit. `sounds.py cast` does this by itself.

## What this user rejects

- Water-drop, bubble and "plop" pops on pop-ups. Dry card, switch, wood or paper instead.
- Long airy whooshes. Keep moves at 0.45 s or less unless the picture itself moves longer.
- Anything that swells into or glides down from an event (risers, "power up", "power down", reverse swells): heard as
  reversed. Before a big moment use silence, not a riser.
- Twinkle, shimmer and magic stings on logos and end cards, **unless the user asks for one by name**. A deep, dry hit works.
- "Glass" clicks on real mouse clicks. A cursor press is a recorded mouse press.
- The same click or swoosh over and over, and extra sounds between the important ones ("no need for extra sfx").
- Sounds out of sync with clicks. Screen recordings have a variable frame rate: convert to constant first
  (`ffmpeg -i in.mp4 -vf fps=60 ...`), then measure every click, never estimate it from a contact sheet.
- A ringing sound cut off by the last frame.
- Re-picking a soundtrack already approved. When the user names windows, change only those windows.

## Describe the sound, not its use

The search hears descriptions. Build them from: **what hits or moves + material + action + size and character + space**.

| On screen | Lazy | Cast this instead |
|---|---|---|
| Card or photo lands | "pop" | a thick paper card dropped flat on a wooden table, dry |
| UI panel slides in | "whoosh" | a short soft cloth swish / a drawer sliding shut, small |
| Chip, tag, tick | "pop" | a small dry plastic switch click / a light fingertip tap on wood |
| Bold word slams | "boom" | a short muffled thud on a wooden floor / a tight low drum hit, dry |
| Handwriting, underline | "scribble" | a felt marker drawing one quick line on paper |
| Counter runs | "counter" | fast light mechanical ticking / a split-flap board turning / banknotes counted |
| Chart bar grows | "riser" | a brush stroke on canvas / a tape measure pulled out |
| Zoom, push | "whoosh" | a quick tight air movement / a camera lens zoom motor |
| Whip to the next place | "transition" | a fast jacket sleeve swipe, close |
| Warning, wrong | "buzzer" | a rubber stamp hit / a pencil snapping |
| Price, money | "cha-ching" | a few coins set down on a counter |
| Glass UI, app | "futuristic ui" | a soft glass tap with a fingertip / a muted marimba note |
| Logo, end card | "sparkle" | a deep soft drum hit in a dry room / a heavy book closing |
| Phone, message | "notification" | a short vibration on a table + one soft tone |

If a description finds nothing above 2, change the material before the adjectives, then try the nearest real object.

## Layers, for main moments only

Three parts at most, each in its own range, together one sound:
1. **Body:** the thing itself (wood, paper, drum).
2. **Weight:** a short low thud, `lowpass` 200-500, `gain_db` -4 to -8. Skip it in clean UI films.
3. **Air or detail:** a light crackle, paper, dust, `highpass` 400-2000, `gain_db` -6 to -10.

## Fitting voice and music

- The voice wins from 1 to 4 kHz. Under words choose darker or shorter, or use `lowpass` 2000-3000.
- Music plays: land hits on its beat if one is within 50 ms, otherwise stay on the picture.
- The music already hits there? Let it. Add only the detail it lacks (paper, click), not a second drum.
- A tonal sound against music must be in its key: `mix.py` tunes it; if it still clashes, choose an unpitched sound.
- Repeated small taps get quieter as they go on, the last one slightly stronger: that reads as a hand, not a machine.
- Same room for everything: do not put a hall-reverb hit next to dry close foley.
