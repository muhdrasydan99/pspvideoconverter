# PSP Video Converter

A dark, XMB-inspired desktop front end for the `pspconvert_draganddrop_burnsub.bat`
pipeline. Drop videos in, pick your subtitle settings, and it produces PSP-ready
`_psp.mp4` files plus `.THM` thumbnails.

Built with **PySide6** and your local **ffmpeg**.

<img width="2560" height="1440" alt="psp_xmb_preview" src="https://github.com/user-attachments/assets/b30a26dc-5db8-44fe-9e0d-b53885229661" />

---

## Run it

Double-click **`PSP Converter.bat`** in the parent folder, or:

```
PSPConverter\run.bat
```

or directly:

```
cd PSPConverter
py main.py
```

`run.bat` uses `pyw` when available so no console window hangs around. If the app
fails to start, run `py main.py` from a terminal to see the error.

## Build a portable .exe

The finished app can be packaged with its own copy of ffmpeg, so the target PC
needs **no Python and no ffmpeg** — copy the folder, run the .exe.

```
cd PSPConverter
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```

Output:

- `dist\PSPVideoConverter\` — the portable folder (`PSPVideoConverter.exe`
  plus `_internal`)
- `dist\PSPVideoConverter-1.0.0-portable.zip` — about 120 MB, ready to copy to
  another machine or a USB stick

Unzip anywhere and run `PSPVideoConverter.exe`. At the end of every build the
script runs the packaged app with `--selftest`, which creates a test clip,
probes it, burns subtitles and writes a thumbnail, then prints `RESULT: PASS`.
That verifies the bundle really works before you ship it.

Prefer one single file? Add `-OneFile`:

```
.\build_exe.ps1 -OneFile
```

That produces `dist\PSPVideoConverter.exe`. It is one self-contained file, but
it unpacks ~300 MB to `%TEMP%` on every launch (a few seconds), so the folder
build starts faster and is friendlier to antivirus scanners.

Notes:

- The build embeds `..\ffmpeg\bin\ffmpeg.exe` and `ffprobe.exe` (about 200 MB
  of the total). They are found automatically at runtime.
- You can override the bundled ffmpeg later by putting a newer `ffmpeg\bin`
  folder next to `PSPVideoConverter.exe`, or by setting `FFMPEG_PATH`.
- Unsigned builds may trigger a SmartScreen prompt on other PCs; "More info →
  Run anyway" is expected.
- Requires PySide6 and PyInstaller on the build machine (`py -m pip install
  pyinstaller` if it is missing).

### ffmpeg

The app looks for ffmpeg/ffprobe in this order:

1. `FFMPEG_PATH` environment variable
2. `ffmpeg\bin` inside the portable build
3. `ffmpeg\bin` next to the exe (a manual override)
4. `PSPConverter\ffmpeg\bin`
5. `..\ffmpeg\bin` (your existing portable copy)
6. `PATH`

Your current setup already resolves to the bundled `ffmpeg 9.0.2` in
`..\ffmpeg\bin`, so nothing to install.

---

## What it does

Exact profile from the original batch file:

- H.264 **Baseline**, level **3.0**, `yuv420p`, no B-frames, 1 reference frame
- 800 kbps default (600 / 800 / 1000 / 1200 / 1500 selectable), maxrate 1.25×,
  bufsize 1.875×
- BT.709 primaries with `smpte170m` transfer, 90000 timescale
- AAC 160 kbps, 48 kHz stereo
- Lanczos scaling + padding + optional unsharp, `-brand mp42`

Per video:

- **Video**: resolution 480×272 (native PSP), 368×208, 320×240; bitrate;
  sharpen on/off; fit mode (pad / crop / stretch)
- **Audio**: audio track picker, 96–192 kbps
- **Subtitles**: Off / Embedded track / External file
  - Text tracks (srt, ass, subrip, mov_text…) are extracted to ASS, the canvas is
    rewritten to the output resolution, and burned with `force_style`
  - Bitmap tracks (PGS, DVD, DVB, XSUB) use the overlay path from the batch
  - Style editor: font, size, colour, outline, shadow, bottom margin — with a
    live sample rendered in the preview card
  - Sidecar `.srt` / `.ass` / `.ssa` / `.vtt` next to a single dropped video is
    attached automatically
- **Output**: source folder or custom, filename suffix (`_psp` default),
  `.THM` thumbnail on/off + frame time

Queue any number of files; settings apply to all of them (per-file track
fallback: if a file lacks the chosen track it uses its first text track).

## Controls

| Key | Action |
| --- | --- |
| `←` `→` | switch category |
| `↑` `↓` | move between items |
| `Enter` / `Space` | activate / cycle value |
| mouse wheel | cycle value under cursor |
| `Ctrl+O` | add videos |
| `Esc` | cancel the running encode |
| drag & drop | add videos, or a subtitle file |

The footer START button runs the queue; it becomes CANCEL while encoding, and
`Esc` / closing the window cancels safely (partial files are removed).

## Notes

- The first run of a converted file keeps `-map_metadata -1`, so tags/cover art
  are dropped just like the batch file.
- Output is written next to the source by default and **overwrites** an existing
  `_psp.mp4`.
- Subtitles need a font that exists on this machine; the default is Arial.
- `--demo --shot out.png` renders the interface off-screen to a PNG (developer
  convenience, used to check the theme).
- `--selftest report.txt` runs a real encode with the bundled tools and writes a
  pass/fail report — handy for checking a portable build.
