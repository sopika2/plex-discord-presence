# Plex Discord Rich Presence

Shows what you're watching in Plex as your Discord activity, laid out like
Crunchyroll's:

```
Watching Plex
  [poster]  Even the Student Council Has Its Holes!
            S1 E1 - Even High School Boys Have Their Holes...
            10:35 ━━━━━━━●──────── 23:41
```

- "Watching" activity with the show's poster, season/episode and title
- Progress bar while playing; "Paused at 12:01 / 23:41" while paused
- Films show the year, music shows as "Listening to" with album art
- Works with every Plex server you own (home and remote) at once
- Starts and stops together with the Plex desktop app, so nothing runs
  while Plex is closed

Windows only. Needs the Discord desktop app and the Plex desktop app.

## Setup

1. Install [Python 3](https://www.python.org/downloads/) (tick
   "Add python.exe to PATH" in the installer).
2. Download the zip from the
   [latest release](https://github.com/sopika2/plex-discord-presence/releases/latest),
   unzip it anywhere you'll keep it, and double-click **`setup.bat`**. If
   Windows shows "Windows protected your PC", click **More info → Run
   anyway**. Setup will:
   - install the two Python packages it needs,
   - open your browser to sign in to Plex (normal Plex login, no token
     copying),
   - find your Plex app,
   - ask whether to start the Discord status whenever you open Plex.
     Saying yes changes the Start-menu "Plex" entry; Windows asks for
     admin rights if that entry is shared by all users on the PC.
3. In Discord, turn on **Settings → Activity Privacy → Share my activity**.

Then open Plex from the Start menu or search as usual and play something.

### Rounded posters (optional)

Discord shows app images in a square tile. With a free
[ImgBB](https://imgbb.com) API key (get it at https://api.imgbb.com) the
poster is drawn full-height with rounded corners, like Crunchyroll's. Setup
asks for the key; you can also add it later as `imgbb_api_key` in
`config.json`. Without it the poster has square corners.

## Day to day

- Open Plex from the Start menu or search: the status starts with it and
  stops when you close Plex.
- If a Plex update resets the Start-menu entry, run `setup.bat` again.
- To undo the Start-menu change, run in PowerShell:
  `powershell -ExecutionPolicy Bypass -File point-plex-shortcut.ps1 -Restore`
  (as administrator if setup asked for admin rights).
- `run.bat` runs the status in a console window, handy for checking what
  it does (log also goes to `presence.log`).

## Settings (`config.json`)

Written by setup; edit by hand if you want to change something.

- `auto_discover_servers` (default `true`): watch every Plex server you own,
  found through plex.tv, so a changed IP address doesn't break anything.
  Set to `false` to only watch `plex_url`.
- `plex_username`: only show this account's playback (set by setup).
- `plex_exe`: where the Plex desktop app is (set by setup).
- `discord_client_id`: the Discord application the status is shown as. The
  default one is called "Plex". To use your own name or art, create an
  application at https://discord.com/developers/applications and put its
  Application ID here.
- `show_posters` / `show_progress` / `show_button`: turn parts off.
- `poster_style`:
  - `"portrait"` (default): tall poster with rounded corners (needs the
    ImgBB key, otherwise same as `"portrait_flat"`)
  - `"portrait_flat"`: tall poster, square corners, no uploads
  - `"square"`: square crop around the main subject
  - `"raw"`: the poster as is; Discord squashes it

  Delete `poster_cache.json` after changing this.
- `poll_seconds` / `active_poll_seconds`: how often Plex is checked when
  idle and while something plays.

## Privacy

- Discord only receives titles, times and public poster image URLs.
- Your Plex token stays on your PC; it's only sent to your own servers and
  to plex.tv.
- Posters come from Plex's public artwork (TMDB/TVDB). With an ImgBB key, the
  rounded version of that public poster is uploaded to your ImgBB account,
  once per title. Nothing from your own server is uploaded.
- `config.json` holds your Plex token and ImgBB key; it's in `.gitignore`, so
  it never ends up on GitHub.

## Notes

- Posters need libraries matched with the current *Plex Movie* / *Plex TV
  Series* agents. Items from old agents show the Plex logo instead.
- Discord can't freeze a progress bar, so while paused your position is
  shown in the text and Discord's own timer counts how long you've been
  paused.
- The "View on Plex" button is only visible to others; Discord hides your
  own buttons from you.
