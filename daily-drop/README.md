# Daily Drop

A content engine that runs on your own computer: put in a memory card, tell it what you're looking for, and it finds the footage, edits it live in front of you, and hands back a rough cut, a 4K final, Shorts/Reels, covers, a caption and a posting calendar.

Built from the walkthrough in [this video](https://www.tiktok.com/@builtxzero/video/7715130287734344973).

## Run it

**On a Mac, one line in Terminal sets everything up** (no password needed), keeps it running in the background and puts a Daily Drop icon on your Desktop:

```
bash -c "$(curl -fsSL https://raw.githubusercontent.com/alygonzalestalent-ai/A818/claude/modest-davinci-wnn1yw/daily-drop/install.sh)"
```

To run it by hand instead you need Python 3.9+ and ffmpeg (`brew install ffmpeg`, or `pip install imageio-ffmpeg`).

```
cd daily-drop
python3 server.py
```

Then open http://127.0.0.1:8766/edit.html

On a Mac you can skip the Terminal: double-click **Start Daily Drop.command**. The first time, right-click it and choose Open so macOS allows it.

No real footage handy? `python3 make_sample_footage.py` makes a pretend memory card and prints what to type into **Find footage**.

## What each page does

| Page | What it does |
| --- | --- |
| **Find footage** | Scans a card or folder for video filmed in a date range. Words you type ("hair tutorial") are matched against file and folder names using the labels in Sorting rules; camera files are usually just numbered, so when no name matches, the date range decides. *Upload & start editing* copies the clips into the library and starts the edit. |
| **Edit room** | The live edit. Makes small editing copies, listens for where you talk, keeps talking at 1x, cuts long pauses, speeds hands-on stretches up 4–8x under music, puts STEP title cards on screen, renders a rough cut, then waits for you. Take pieces out or put them back and re-render (only changed pieces are redone). *Render final 4K* rebuilds the same cut from the original clips. Also lists every voiceover spot with its timing, and forms the caption (with chapters) from your products and step titles. |
| **Shorts & Reels** | Three vertical 1080×1920 cuts per video. |
| **Covers** | Three cover images per video with the title on them. |
| **Calendar** | A posting plan for each video: long-form first, then one short per day on each page. |
| **Stats** | What the engine has processed. |
| **Sorting rules** | Every number the edit is based on (what counts as silence, speeds, music levels, short length) and the footage labels. |
| **Settings** | Library folder, your own music file, usual posting hour. |

## Not built in

- **Auto-posting, replying to comments and DMs, and platform stats.** Each platform (YouTube, Instagram, Facebook, TikTok, Lemon8) needs its own developer app and login. The calendar works as a queue until that's connected: post the file, press *Mark posted*.
- **Captions** switch on after `pip install faster-whisper` (it downloads a speech model the first time). Without it the Captions step is skipped and says so.
- **Finding footage by what's in the picture.** It goes by dates and names, not by watching the clips.
- "Talking" is detected by sound level, so loud background noise during hands-on work counts as talking. Tune *Quieter than this* in Sorting rules for your room.

Everything it makes lives in `library/<video>/` (`rough.mp4`, `final_4k.mp4`, `shorts/`, `covers/`, `captions.srt`).
