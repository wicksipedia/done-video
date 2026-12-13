# done-video

A Claude Code plugin that records a narrated before/after demo video of a bug
fix. Playwright drives the app on each of two git refs, a locally-run voice
clone reads the narration, and ffmpeg assembles the result into a 1080p MP4.

It follows the [SSW done video rule](https://www.ssw.com.au/rules/done-video):
show the pain, then show it solved.

## Watch a demo

Pressing **Enter** to save a draft used to erase the title. This 49-second
SSW demo shows the same steps before and after the fix. Turn on sound to
hear Matt’s cloned voice as his avatar walks you through each step.

https://github.com/user-attachments/assets/6a19bd39-4c5f-4f98-93a6-2c2663d0a9d9

## Install

```
/plugin marketplace add wicksipedia/done-video
/plugin install done-video
```

Then ask for a done video of a fix, and the skill takes it from there.

## What it does

1. Reads the narration script and renders every line in the presenter's voice.
2. Checks out the broken ref, starts the dev server, and drives the app through
   the reproduction steps while recording.
3. Checks out the fixed ref and repeats the identical steps.
4. Measures the offset between Node's clock and the video's, places each line at
   the beat it belongs to, mixes, and concatenates with title cards.

Before a screen change, the narrator names the action and its purpose.
For example, you hear "I'll click Edit draft to open the form" before
the pointer moves. A ring marks the click. For keyboard actions, you hear
"Now I'll press Enter to save the form" before the Enter keycap appears.
Keycaps stay visible across page loads even with captions off.
See [the recording examples](skills/done-video/SKILL.md#explain-each-screen-change-before-it-happens).

## Add a local avatar

Put two square PNGs in `~/.done-video/avatar/`. Use the same transparent
canvas and head position for both. Name the resting pose `closed.png` and the
speaking pose `open.png`. You can add `small.png` and `wide.png` for quieter
and louder syllables. Only the mouth should change.

The avatar sits at the bottom right. It moves left for steps that use that
corner and returns when the corner is clear. The mouth follows the volume of
the narration, so clicks and music cues leave it still. The renderer runs
locally. No portraits ship with the plugin.

Set `AVATAR_DIR` to another presenter's folder or use `AVATAR_DIR=off` to
record without a head. If you skip setup, the video has no avatar.
See [the skill](skills/done-video/SKILL.md#local-avatar) for placement controls.

## Theme the cut screens

You can change the theme without recording the demo again. These samples
show the same bug and fix in each of the three offline themes.

| Theme | Before the fix | After the fix |
| --- | --- | --- |
| [SSW](skills/done-video/kit/themes/ssw.css) | ![SSW logo and a red cross on charcoal. Saving clears the title.](docs/themes/ssw-before.png) | ![SSW logo and a green tick on charcoal. Saving keeps the title.](docs/themes/ssw-after.png) |
| [Signal](skills/done-video/kit/themes/signal.css) | ![Red cross on burgundy. Saving clears the title.](docs/themes/signal-before.png) | ![Green tick on teal. Saving keeps the title.](docs/themes/signal-after.png) |
| [TinaCMS](skills/done-video/kit/themes/tinacms.css) | ![The llama's speech bubble shows a red cross. Saving clears the title.](docs/themes/tinacms-before.png) | ![The llama's speech bubble shows a green tick. Saving keeps the title.](docs/themes/tinacms-after.png) |

The arrow and click ring use the accent colour on each card. SSW uses red,
TinaCMS uses orange, and Signal changes from coral to mint. To choose a
different pointer colour in your stylesheet, set `body { --cursor-color: #cc4141; }`.

To use SSW for one video, run this in your working copy of the kit.
Swap `ssw.css` for `signal.css` or `tinacms.css` to try another theme.

```bash
APP_DIR=/path/to/app CARD_THEME="$PWD/themes/ssw.css" ./assemble.sh
```

Save a stylesheet at `~/.done-video/cards.css` to use it for all your demos.
Use `CARD_THEME=default` to return to the original dark cards. See
[Cut screens](skills/done-video/SKILL.md#cut-screens) for the CSS selectors
and title settings.

## Choose a voice delivery

The default `expressive` mode generates four takes per line. Among takes
that pass the ending and pitch checks, it prefers a wider pitch range.
Listen to the selected take before recording.

For a faster render, set `VOICE_DELIVERY=standard` when you run `clone.py`
or `harness.sh`. Standard mode keeps the first take that passes the ending
checks. A beat's `delivery` setting in `beats.json` overrides the video setting.

## Requirements

- **Apple Silicon.** The voice cloning runs on MLX, which is Metal-backed. The
  rest of the pipeline is portable; a Linux port means swapping the TTS.
- `ffmpeg` and `jq` (`brew install ffmpeg jq`)
- Python 3.10+ and Node 20+
- The app being recorded must already depend on `@playwright/test`, with its
  browsers installed. The recorder borrows Playwright from the app rather than
  shipping a second copy of Chromium.
- A deterministic reproduction of the bug, and two git refs to show it across.

The first run downloads roughly 2 GB of model weights from Hugging Face.

## Your voice is not included

No voice reference ships with this plugin, and it will not run without one. A
cloned voice is a person's likeness, so the presenter supplies their own: about
ten seconds of clean single-speaker audio, plus a word-for-word transcript of
that exact cut. The skill walks through cutting and transcribing it, and the
pipeline stops with instructions if it is missing.

Keep voice references and avatar poses outside the repository. Save your
usual introduction in `~/.done-video/voice/intro.txt` beside `signoff.txt`.
The skill copies those lines into the script. Set `DONE_VIDEO_HOME` to
change the shared home for the voice, avatar, and card theme.

## Check the kit

Run this from the repository root with the Python environment you use for
the kit. Point `APP_DIR` at a project with Playwright and Chromium installed.

```bash
APP_DIR=/path/to/app ~/.done-video/.venv/bin/python tests/smoke.py
~/.done-video/.venv/bin/python tests/test_delivery.py
```

The test clicks Save and submits a form with Enter on local pages.
It uses generated tones and coloured squares in a temporary directory.
It decodes the MP4 to check narration timing, mouth movement, placement,
pointer colour, click animation, and the Enter keycap across a page load.
It also checks the marks and pointer colours on all three themes and
renders the default cards with the avatar disabled.
It needs no voice model, personal artwork, running server, or git checkouts.
The delivery test uses synthetic pitch sweeps to check which take the kit keeps.

## Licence

MIT. See [LICENSE](LICENSE).

The pipeline uses [mlx-audio](https://github.com/Blaizzy/mlx-audio) (MIT) with
Qwen3-TTS (Apache 2.0). Both permit commercial use. The outcome cues are
synthesised at build time rather than sampled, so there is no third-party audio
in the repository.
