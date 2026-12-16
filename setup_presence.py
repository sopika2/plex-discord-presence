"""One-time setup, started by setup.bat.

1. Signs you in to Plex in your browser (no token copying).
2. Finds the Plex desktop app.
3. Optionally hooks the Start-menu "Plex" entry so the presence starts and
   stops together with Plex.
"""

import json
import os
import subprocess
import sys
import time
import urllib.parse
import uuid
import webbrowser

import requests

import plex_presence as pp

PRODUCT = "Plex Discord Presence"
HERE = pp.SCRIPT_DIR


def load():
    cfg = dict(pp.DEFAULT_CONFIG)
    if os.path.exists(pp.CONFIG_PATH):
        with open(pp.CONFIG_PATH, encoding="utf-8") as f:
            cfg.update(json.load(f))
    return cfg


def save(cfg):
    with open(pp.CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def ask(question, default=True):
    hint = "[Y/n]" if default else "[y/N]"
    answer = input(f"{question} {hint} ").strip().lower()
    return default if not answer else answer.startswith("y")


def plex_sign_in(cfg):
    cid = cfg.get("plex_client_identifier") or str(uuid.uuid4())
    cfg["plex_client_identifier"] = cid
    h = {"X-Plex-Client-Identifier": cid, "X-Plex-Product": PRODUCT,
         "Accept": "application/json"}
    pin = requests.post("https://plex.tv/api/v2/pins?strong=true",
                        headers=h, timeout=15).json()
    url = "https://app.plex.tv/auth#?" + urllib.parse.urlencode({
        "clientID": cid, "code": pin["code"],
        "context[device][product]": PRODUCT})
    print("Opening your browser to sign in to Plex...")
    print("(if it doesn't open, copy this link into your browser)\n  " + url)
    webbrowser.open(url)
    for _ in range(300):  # up to 10 minutes
        time.sleep(2)
        r = requests.get(f"https://plex.tv/api/v2/pins/{pin['id']}",
                         headers=h, timeout=15).json()
        token = r.get("authToken")
        if token:
            user = requests.get("https://plex.tv/api/v2/user",
                                headers={**h, "X-Plex-Token": token}, timeout=15).json()
            cfg["plex_token"] = token
            cfg["plex_username"] = user.get("title") or user.get("username", "")
            print(f"Signed in as {cfg['plex_username']}.")
            return
    sys.exit("Plex sign-in timed out - run setup.bat again.")


def find_plex_exe():
    """Plex desktop app location, from its Start-menu shortcut if possible."""
    ps = (
        "$c = @(\"$env:ProgramData\\Microsoft\\Windows\\Start Menu\\Programs\\Plex\\Plex.lnk\","
        " \"$env:APPDATA\\Microsoft\\Windows\\Start Menu\\Programs\\Plex\\Plex.lnk\") |"
        " Where-Object { Test-Path $_ } | Select-Object -First 1;"
        " if ($c) { (New-Object -ComObject WScript.Shell).CreateShortcut($c).TargetPath }")
    backup = os.path.join(HERE, "Plex (original).lnk")
    if os.path.exists(backup):  # already hooked: the real target is in the backup
        ps = ("(New-Object -ComObject WScript.Shell).CreateShortcut('"
              + backup.replace("'", "''") + "').TargetPath")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                             capture_output=True, text=True, timeout=30).stdout.strip()
        if out.lower().endswith("plex.exe") and os.path.exists(out):
            return out
    except (OSError, subprocess.SubprocessError):
        pass
    for path in (r"C:\Program Files\Plex\Plex\Plex.exe",
                 os.path.expandvars(r"%LOCALAPPDATA%\Programs\Plex\Plex.exe")):
        if os.path.exists(path):
            return path
    return None


def hook_start_menu():
    script = os.path.join(HERE, "point-plex-shortcut.ps1")
    shared = os.path.exists(os.path.expandvars(
        r"%ProgramData%\Microsoft\Windows\Start Menu\Programs\Plex\Plex.lnk"))
    if shared:
        print("Windows will ask for admin rights (the Plex shortcut is shared by all users).")
        quoted = script.replace("'", "''")
        cmd = ("Start-Process powershell -Verb RunAs -Wait -ArgumentList "
               f"'-NoProfile','-ExecutionPolicy','Bypass','-File','\"{quoted}\"'")
        subprocess.run(["powershell", "-NoProfile", "-Command", cmd])
    else:
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                        "-File", script])


def main():
    print(f"== {PRODUCT} setup ==\n")
    cfg = load()

    if cfg.get("plex_token") and not ask("You're already signed in to Plex. Sign in again?", False):
        pass
    else:
        plex_sign_in(cfg)

    exe = find_plex_exe()
    if exe:
        cfg["plex_exe"] = exe
        print(f"Plex app: {exe}")
    else:
        print("Couldn't find the Plex desktop app - set \"plex_exe\" in config.json by hand.")

    if not cfg.get("imgbb_api_key"):
        print("\nOptional: an imgbb.com API key gives rounded, Crunchyroll-style posters")
        print("(free account, key at https://api.imgbb.com). Without one, posters are square-cornered.")
        cfg["imgbb_api_key"] = input("ImgBB API key (Enter to skip): ").strip()

    save(cfg)
    print("\nSaved config.json.")

    if exe and ask("\nStart the Discord status automatically whenever you open Plex?"):
        hook_start_menu()

    print("\nAll set. Make sure Discord's Settings > Activity Privacy > 'Share my activity' is on,")
    print("then open Plex from the Start menu and play something.")


if __name__ == "__main__":
    main()
