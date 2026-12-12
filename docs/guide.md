# PipTV guide

[Português (Brasil)](guia.pt-BR.md)

PipTV shows the videos you keep on your computer on your Roku TV, with posters, seasons and "continue
watching". This guide goes from nothing to the first video on the TV.

> PipTV is at an early stage: so far it has run on one computer and one Roku TV. If something does not work,
> say so in [Issues](https://github.com/fxlip3/PipTVOpen/issues) (see [Asking for help](#asking-for-help)).

## What you need

- A computer with Windows 10 or 11.
- A Roku TV (or a Roku player plugged into the TV).
- The TV and the computer **on the same router**, by Wi-Fi or cable. A "guest" network will not do.

Nothing of PipTV runs hidden: it only works while its window is open and turned on. Close the window and
everything is off.

## Install PipTV on the computer

1. Download **PipTV-Setup** from the [latest release](https://github.com/fxlip3/PipTVOpen/releases/latest) (under "Assets").
2. Open it. PipTV has no digital signature yet, so Windows may say *"Windows protected your PC"*: click
   **More info** and then **Run anyway**.
3. Follow the installer. It installs for your user only (no administrator password) and brings everything PipTV
   needs. At the end, open **PipTV** (it is also in the Start menu).

## 1. Connect the TV (only the first time)

On the **Home** screen, click **Connect the TV**. The assistant has four steps:

1. **Prepare the TV.** PipTV is not in the Roku store; to receive an app like this the TV has a "developer
   mode", which is official and free. On the TV remote press, without hurry: **Home 3 times, up 2 times, right,
   left, right, left, right**. On the screen that opens, choose *Enable installer and restart*, accept the
   agreement and make up a password. The TV restarts.
2. **Find the TV.** PipTV looks for the Roku TVs on your network. Click yours. If it is not listed, type its
   address (on the TV: *Settings > Network > About*).
3. **Password.** Type the password you made up in step 1. PipTV tries it right away.
4. **Install.** The app goes to the TV and opens by itself.

From then on the **PipTV** app is on the TV's home screen, next to the others.

## 2. Add videos

On the **Add** screen, drag the videos (or a whole folder) onto the window. For each one PipTV says, in plain
words, what it is going to do:

- **Just copy**: the TV already plays this video. It takes seconds.
- **Needs converting**: the TV does not play this format, or the subtitle is of the "drawn" kind (common in anime) and
  has to be burned into the picture. The estimated time is shown before it starts.

Check the name PipTV gave the title (movie or series) and click **Add to the library**. **Your original files are never
changed**: PipTV makes its own copy for the TV, in the library folder.

## 3. Watch

1. On the computer, click **Turn on**.
2. On the TV, open the **PipTV** app. It finds the computer by itself.

To stop, click **Turn off** or close the window.

## Posters and overviews

On the **Library** screen PipTV asks how you want posters and overviews:

- **Look them up online**: they come from the TMDB site, with a free key of your own. PipTV shows how to get it.
- **I will add them myself**: you choose the pictures and write the texts.
- **Keep it simple**: PipTV uses frames of the video itself and the file name.

Either way you can click a title and change its name, overview and poster, and each episode's title and picture.
"Remove" sends things to the Windows Recycle Bin.

## The TV does not find the computer

The TV says it did not find PipTV. It is almost always one of these:

1. **PipTV is off.** Open PipTV on the computer and click Turn on. The TV keeps looking and gets in by itself.
2. **The Windows firewall is blocking it.** The first time you turn PipTV on, Windows asks whether to allow it:
   answer *Allow*. If you answered *Cancel*, it can be fixed (see below).
3. **Different networks.** The TV and the computer have to be on the same router.
4. **A VPN is on on the computer.** Turn it off and try again.

In PipTV, on the Home screen, click **Not working?**. It checks all of this and says what it found, with a
button that opens the right Windows screen when something has to change. It changes nothing by itself.

If none of that helps, the TV has a **type the address** option: the number to type is shown on PipTV's Home
screen while it is on.

## Asking for help

In **Settings**, click **Copy the problem report** and paste the text when you ask for help in
[Issues](https://github.com/fxlip3/PipTVOpen/issues) (it needs a free GitHub account). It carries no names of videos, addresses, folders or passwords.

## Common questions

**Do I have to leave the computer on?** Yes, while watching: the videos stay on the computer. PipTV keeps the
computer from sleeping in the middle of a film.

**Does developer mode harm the TV?** No: it is a feature of Roku itself and can be turned off on the same
screen where it was turned on. It holds one app at a time: if you install another developer app, it replaces PipTV.

**Do my videos go to the internet?** No. Everything stays inside your home. The only thing that goes out, and
only if you choose "look them up online", is the name of the film or series, to find its poster.

**Why does the subtitle have to be "burned in"?** A Roku can only draw simple subtitles. Subtitles with signs,
colours and positions (fansub ones) turn into a mess on it; burned into the picture, they look exactly as made.
