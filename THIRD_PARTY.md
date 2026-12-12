# Third-party software and assets

PipTV itself is licensed under the GNU General Public License v3 or later (see `LICENSE`).

| Component | Used for | License |
|---|---|---|
| [FFmpeg](https://ffmpeg.org) (GPL build with libx264, libass, zimg) | converting videos, reading streams, extracting frames | GPL-3.0-or-later. Not in this repository; the Windows installer carries an unmodified build (see below). |
| [Pillow](https://python-pillow.org) | resizing posters and thumbnails | MIT-CMU (HPND) |
| [pywebview](https://pywebview.flowrl.com) | the program window (it shows the page with Microsoft Edge WebView2, which comes with Windows 11 and with most up-to-date Windows 10) | BSD-3-Clause |
| [Sora](https://fonts.google.com/specimen/Sora) font | titles in the Roku app (`roku-app/fonts`) | SIL Open Font License 1.1 (`roku-app/fonts/OFL-Sora.txt`) |
| [Manrope](https://fonts.google.com/specimen/Manrope) font | text in the Roku app (`roku-app/fonts`) | SIL Open Font License 1.1 (`roku-app/fonts/OFL-Manrope.txt`) |

The font files are static instances generated from the variable fonts with fontTools; the font names were not changed.

## Inside the Windows installer

The installer (`PipTV-Setup-<version>.exe`, made by `tools/build_installer.py`) carries everything PipTV needs, so
that nothing else has to be installed. The licence texts are installed with the program: `LICENSE.txt` (PipTV),
`ffmpeg\LICENSE.txt` and the folder `licenses`, whose `README.txt` lists the exact version of each package that
went into that installer.

### FFmpeg

**FFmpeg 9.1**, unmodified: `ffmpeg.exe` and `ffprobe.exe` taken from the build
**`ffmpeg-9.1-essentials_build`** by Gyan Doshi ([gyan.dev](https://www.gyan.dev/ffmpeg/builds/)).

- License: GNU General Public License version 3 (installed as `ffmpeg\LICENSE.txt`).
- The file: <https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip>
  (also at <https://github.com/GyanD/codexffmpeg/releases/tag/9.1>),
  SHA-256 `b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd`. The build script refuses any other file.
- **Source code of this exact build:** <https://github.com/FFmpeg/FFmpeg/commit/74e4393595>
- The libraries compiled into it (x264, x265, libass, zimg and the others) and the version of each are listed at
  the end of the build's own readme, installed as `ffmpeg\README.txt`; `ffmpeg\SOURCE.txt` repeats the links above.

### Python and the packages around the window

| Component | Used for | License |
|---|---|---|
| [Python](https://www.python.org) 3.11 (interpreter and standard library, with the libraries it ships: OpenSSL, libffi, bzip2, xz, expat, zlib, mpdecimal) | running PipTV | PSF License (`licenses\Python-LICENSE.txt`, which holds the notices of those libraries too) |
| Microsoft Visual C++ runtime (`VCRUNTIME140.dll`, part of Python's Windows distribution) | needed by Python | Microsoft's redistributable terms |
| [PyInstaller](https://pyinstaller.org) bootloader and start-up code | what `PipTV.exe` and `piptv-cli.exe` are: they start the Python inside the folder | GPL-2.0-or-later **with an exception** that allows distributing the programs it builds under any licence (`licenses\pyinstaller-*\COPYING.txt`) |
| [Pillow](https://python-pillow.org) | resizing posters and thumbnails | MIT-CMU (HPND) |
| [pywebview](https://pywebview.flowrl.com) | the program window | BSD-3-Clause |
| Microsoft Edge WebView2 SDK libraries (`Microsoft.Web.WebView2.*.dll`, `WebView2Loader.dll`; they come inside pywebview) | talking to the WebView2 of Windows | BSD-3-Clause-style licence of Microsoft (`licenses\Microsoft-WebView2-SDK.txt`) |
| [pythonnet](https://pythonnet.github.io) and [clr_loader](https://github.com/pythonnet/clr-loader) | let Python use the .NET of Windows (pywebview needs it) | MIT |
| [cffi](https://cffi.readthedocs.io) and [pycparser](https://github.com/eliben/pycparser) | used by clr_loader | MIT; BSD-3-Clause |
| [bottle](https://bottlepy.org) | part of pywebview | MIT |
| [proxy_tools](https://github.com/jtushman/proxy_tools) | part of pywebview | MIT (the package ships no licence text; `licenses` has a notice made from its own description) |
| [typing_extensions](https://github.com/python/typing_extensions) | part of pywebview | PSF-2.0 |

The build stops if a package that is not named in this file ends up inside the installer.

The installer and the uninstaller themselves are made with [Inno Setup](https://jrsoftware.org/isinfo.php),
Copyright (C) 1997-2026 Jordan Russell, portions Copyright (C) 2000-2026 Martijn Laan (Inno Setup License).

## TMDB

Posters, backdrops and overviews are optional and come from [TMDB](https://www.themoviedb.org) through the
user's own API key. This product uses the TMDB API but is not endorsed or certified by TMDB. The TMDB logo
(`piptv/app/ui/tmdb.svg`, from TMDB's logos page) is TMDB's, shown next to that notice for attribution as TMDB's
terms ask.

## Roku

Roku is a trademark of Roku, Inc. PipTV is an independent project and is not affiliated with or endorsed by Roku.
