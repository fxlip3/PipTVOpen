# PipTV

**Your own videos on the TV, with a streaming-style interface.** &nbsp; [Português (Brasil)](README.pt-BR.md)

PipTV takes the videos you have on your PC, prepares them so the TV can play them directly, and shows them
on a Roku TV with posters, seasons, "continue watching", "skip intro" and "next episode".

**Why it exists.** I made PipTV because I wanted to watch the videos on my computer on my TV, and that was harder
than it should be. A Roku TV is not easy to send things to, there was never a USB stick around, some of what I wanted
to watch was not on any streaming service, and no HDMI cable reached from the PC to the TV. I got excited about the
idea and ended up building the whole thing, to use at home. It is here in case it is useful to someone else.

<p align="center">
  <a href="docs/img/tv-posters.jpg"><img src="docs/img/tv-posters.jpg" width="32%" alt="On the TV: the PipTV app on a Roku TV, with a row of posters"></a>
  <a href="docs/img/add.en.png"><img src="docs/img/add.en.png" width="32%" alt="On the computer: each video marked as just copy or needs converting, with the reason"></a>
  <a href="docs/img/library.en.png"><img src="docs/img/library.en.png" width="32%" alt="On the computer: the library, a grid of posters"></a>
  <br><sub>On the TV: a real screenshot, with the author's own library (posters from TMDB). On the computer: sample videos with made-up titles.</sub>
</p>

It also takes good care of a case the usual tools handle badly: **anime and films with styled subtitles** (ASS
subtitles with signs and typesetting). The Roku cannot draw those, so PipTV burns them into the picture
beforehand, with the original fonts, at a quality [measured against the source](docs/quality.md).

> **Status: first version (0.3).** It works and is used every day at home, but so far on one computer and one
> Roku TV only. See the [Roadmap](#roadmap). The TV app that PipTV installs has a version number of its own,
> shown in the window next to the TV.

## Download and install

1. Download **PipTV-Setup** from the [latest release](https://github.com/fxlip3/PipTVOpen/releases/latest) (under "Assets").
2. Open it. PipTV has no digital signature yet, so Windows may say *"Windows protected your PC"*: click
   **More info** and then **Run anyway**.
3. Follow the installer. It installs for your user only (no administrator password), brings everything PipTV
   needs (FFmpeg included) and adds **PipTV** to the Start menu.

Then follow the [guide](docs/guide.md): it goes from nothing to the first video on the TV. To remove PipTV, use
*Settings > Apps* like any program; your videos stay where they are.

## How it works

1. **Convert.** PipTV looks at each video and decides by itself:
   - the TV already plays it → the video is only copied, in seconds;
   - 10-bit, HEVC, AV1, 4K or HDR → converted to H.264 with your graphics card (NVIDIA, AMD or Intel) or the CPU;
   - styled or image subtitles → burned into the picture; plain subtitles → kept separate, on/off on the TV;
   - more than one audio track → all kept, switchable on the TV.
2. **Turn it on.** A small server on your PC hands the catalogue and the files to the TV. It only runs while
   you leave it on: nothing is installed as a service and nothing starts with the computer. Only the TV app that
   your PipTV installed can see the library: PipTV makes a password of its own and puts it inside the app, so
   nobody types anything, and other devices on the network get nothing.
3. **Watch.** Open the PipTV app on the TV.

Posters and overviews are up to you, three ways: from [TMDB](https://www.themoviedb.org) with your own free
key, your own images and texts, or nothing at all (PipTV then uses frames of the video and the file names).

## Requirements

- Windows 10 or 11, 64-bit (other systems are untested)
- A Roku TV or Roku player in [developer mode](https://developer.roku.com/docs/developer-program/getting-started/developer-setup.md) (free and official; the guide shows how), on the same network as the PC

## Using it

In the window: **Home** turns PipTV on and off, connects the TV (an assistant finds the Roku on your network and
installs the app on it) and checks the connection when something does not work, **Add** takes the videos you drag
in, tells you in plain words what will be done with each one and puts them in the library, **Library** shows your
titles as the TV does and lets you change names, overviews, posters, episode titles and thumbnails (or remove
things, to the Recycle Bin), **Settings** has the library folder, the language and how posters are found.

Step by step, for someone who has never done any of this: the [guide](docs/guide.md).

If you already keep a collection organised for Kodi or Jellyfin, its `.nfo` files, `poster.jpg` and `fanart.jpg`
are used as they are. Library folders:

```
Videos\PipTV\
├─ My Show\                 series with one season
│  ├─ My Show - 01 [TV].mp4
│  └─ info.json             optional: name, year, overview, episode titles
├─ Long Series\
│  ├─ First Arc\            one folder per season
│  └─ Second Arc\
└─ A Movie (2019)\
   ├─ A Movie [TV].mkv
   ├─ poster.jpg            optional
   └─ fanart.jpg            optional
```

## Running it from the source code

For developers. Needs [Python 3.11+](https://www.python.org/downloads/) and [FFmpeg](https://ffmpeg.org)
(`winget install Gyan.FFmpeg`).

```powershell
git clone https://github.com/fxlip3/PipTVOpen.git
cd PipTVOpen
pip install -e .

python -m piptv                                      # open the program (or double-click PipTV.pyw)
```

The same things from the command line:

```powershell
python -m piptv info                                 # where PipTV keeps its files
python -m piptv encoders                             # which video encoders work on this computer
python -m piptv convert "D:\Videos\My Show" --list   # see what would be done, without converting
python -m piptv convert "D:\Videos\My Show" --output "%USERPROFILE%\Videos\PipTV\My Show"
python -m piptv serve                                # turn the server on (Ctrl+C turns it off)
python -m piptv roku install                         # put the app on the TV (address and developer
                                                     # password in config.json: "roku": {"ip", "password"})
```

## Roadmap

- [x] Converter: automatic decisions, NVIDIA and CPU encoding, separate or burned subtitles, several audio tracks
- [ ] AMD and Intel encoding tried and measured on real hardware
- [x] Server and Roku app: home screen, seasons, progress, skip intro, next episode
- [x] One program with a friendly window: add videos by dragging them, see in plain words what will be done
- [x] Library editor: posters, overviews and episode titles without touching a file
- [x] TV assistant: find the TV, install the app, check the connection (firewall, "Public" network, VPN)
- [x] The TV app finds the PC by itself and explains what is wrong (run on one Roku TV)
- [x] Installer with everything inside, in Portuguese and English
- [ ] A digital signature for the installer (so Windows stops warning)
- [ ] Other TVs: a web version and DLNA

AMD (AMF) and Intel (Quick Sync) encoding are implemented and detected automatically, but have not been run on
real hardware yet and their quality settings are not measured ([details](docs/quality.md)). If you have one of
those cards, your results are welcome.

## Development

```powershell
pip install -e ".[dev]"
python -m pytest        # the sample videos are generated by ffmpeg; nothing copyrighted is needed
python -m ruff check .
python tools/ui_shots.py shots   # a picture of every screen of the window, with sample videos
```

The window's tests drive the page in a headless Microsoft Edge through Playwright (they are skipped where
either is missing).

Layout: `piptv/` (the program; `piptv/app/` is the window), `roku-app/` (the BrightScript/SceneGraph app),
`tests/`, `tools/`, `docs/`. How to help: [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[GPL-3.0-or-later](LICENSE). Fonts and other components: [THIRD_PARTY.md](THIRD_PARTY.md).

PipTV is for your own videos. This product uses the TMDB API but is not endorsed or certified by TMDB.
Roku is a trademark of Roku, Inc.; PipTV is not affiliated with Roku.
