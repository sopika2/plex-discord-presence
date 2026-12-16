"""Plex -> Discord Rich Presence, Crunchyroll style.

Shows what you're watching on Plex as a Discord "Watching ..." activity:
show poster, "S1 E5 - Episode Title" line, live progress bar, paused state.

Posters are resolved through Plex's public metadata service
(metadata-static.plex.tv), which serves token-free image URLs - your
Plex token is never embedded in anything Discord (or your friends) see.
"""

import base64
import io
import json
import logging
import os
import sys
import time
import urllib.parse

import requests

from discord_ipc import DiscordIPC, DiscordIPCError

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(SCRIPT_DIR, "config.json")
CACHE_PATH = os.path.join(SCRIPT_DIR, "poster_cache.json")

DEFAULT_CONFIG = {
    # true: find all your own Plex servers through plex.tv and watch them all
    # (plex_url is then ignored). false: only watch plex_url.
    "auto_discover_servers": True,
    "plex_url": "http://127.0.0.1:32400",
    "plex_token": "",
    "plex_username": "",
    # Shared Discord application named "Plex" (shows as "Watching Plex").
    # Replace with your own application's ID to use your own name/art.
    "discord_client_id": "1541448732569112607",
    "show_posters": True,
    "poster_style": "portrait",  # portrait | portrait_flat | square | raw
    "imgbb_api_key": "",
    "show_progress": True,
    "show_button": True,
    "poll_seconds": 5,
    "active_poll_seconds": 2,
    # Only used by "Plex with Discord status.vbs" to start Plex.
    "plex_exe": "C:\\Program Files\\Plex\\Plex\\Plex.exe",
}

PLEX_METADATA_API = "https://metadata.provider.plex.tv/library/metadata/"
PLEX_DISCOVER_URL = ("https://app.plex.tv/desktop/#!/provider/"
                     "tv.plex.provider.discover/details?key=%2Flibrary%2Fmetadata%2F")

# Discord activity types: 0 = Playing, 2 = Listening, 3 = Watching
ACTIVITY_TYPE = {"movie": 3, "episode": 3, "clip": 3, "track": 2}

log = logging.getLogger("plex-presence")


# ---------------------------------------------------------------- config

def load_config():
    if not os.path.exists(CONFIG_PATH):
        log.error("No config.json yet - run setup.bat first.")
        sys.exit(1)

    with open(CONFIG_PATH, encoding="utf-8") as f:
        cfg = {**DEFAULT_CONFIG, **json.load(f)}

    required = ["plex_token", "discord_client_id"]
    if not cfg["auto_discover_servers"]:
        required.append("plex_url")
    missing = [k for k in required if not str(cfg.get(k, "")).strip()]
    if missing:
        log.error("config.json is missing values for: %s - run setup.bat.",
                  ", ".join(missing))
        sys.exit(1)

    cfg["plex_url"] = cfg["plex_url"].rstrip("/")
    cfg["poll_seconds"] = max(2, int(cfg["poll_seconds"]))
    cfg["active_poll_seconds"] = max(1, int(cfg["active_poll_seconds"]))
    if cfg.get("poster_style") not in ("portrait", "portrait_flat", "square", "raw"):
        log.warning("unknown poster_style %r - using 'portrait'", cfg.get("poster_style"))
        cfg["poster_style"] = "portrait"
    return cfg


# ---------------------------------------------------------------- plex

def plex_headers(cfg):
    return {
        "X-Plex-Token": cfg["plex_token"],
        "X-Plex-Client-Identifier": cfg.get("plex_client_identifier") or "PlexDiscordRP",
        "X-Plex-Product": "PlexDiscordRP",
        "Accept": "application/json",
    }


PLEX_RESOURCES = "https://plex.tv/api/v2/resources?includeHttps=1&includeRelay=0"
REDISCOVER_SECONDS = 600


def discover_servers(cfg):
    """Your own Plex servers as [(name, url, token)], each with an address
    that answers right now (LAN addresses are tried first)."""
    if not cfg["auto_discover_servers"]:
        return [("Plex", cfg["plex_url"], cfg["plex_token"])]

    r = requests.get(PLEX_RESOURCES, headers=plex_headers(cfg), timeout=15)
    r.raise_for_status()
    servers = []
    for res in r.json():
        if "server" not in res.get("provides", "") or not res.get("owned"):
            continue
        conns = sorted((c for c in res.get("connections", []) if not c.get("relay")),
                       key=lambda c: not c.get("local"))
        for c in conns:
            try:
                requests.get(c["uri"] + "/identity", timeout=3).raise_for_status()
            except requests.RequestException:
                continue
            servers.append((res["name"], c["uri"],
                            res.get("accessToken") or cfg["plex_token"]))
            break
    log.info("Plex servers: %s",
             ", ".join(f"{n} ({urllib.parse.urlparse(u).hostname.split('.')[0]})"
                       for n, u, _ in servers) or "none reachable")
    return servers


def get_now_playing(cfg, servers):
    """Return the active session item for the configured user on any of
    the servers, or None. Raises only if every server failed."""
    wanted = cfg["plex_username"].strip().lower()
    errors = 0
    for name, url, token in servers:
        try:
            r = requests.get(url + "/status/sessions",
                             headers={**plex_headers(cfg), "X-Plex-Token": token},
                             timeout=10)
            r.raise_for_status()
        except requests.RequestException as e:
            errors += 1
            log.debug("%s unreachable: %s", name, e)
            continue
        for item in r.json().get("MediaContainer", {}).get("Metadata", []):
            user = item.get("User", {}).get("title", "").lower()
            if wanted and user != wanted:
                continue
            if item.get("type") in ACTIVITY_TYPE:
                return item
    if servers and errors == len(servers):
        raise requests.ConnectionError("no Plex server answered")
    return None


# ---------------------------------------------------------------- posters

class PosterCache:
    """guid -> public poster URL (or None), persisted across runs."""

    def __init__(self, path):
        self.path = path
        try:
            with open(path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}

    def save(self):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
        except OSError as e:
            log.warning("could not save poster cache: %s", e)


def poster_guid(item):
    """The plex:// guid whose artwork best represents the item."""
    kind = item.get("type")
    if kind == "episode":
        return item.get("grandparentGuid")  # the show's poster
    if kind == "track":
        return item.get("parentGuid") or item.get("grandparentGuid")  # album art
    return item.get("guid")


def metadata_id(item):
    guid = poster_guid(item) or ""
    if guid.startswith("plex://"):
        return guid.rsplit("/", 1)[-1]
    return None


# Public artwork CDNs that Plex's metadata service hands out. URLs from
# these hosts never carry auth tokens, so they're safe to show Discord.
ART_HOSTS = ("metadata-static.plex.tv", "image.tmdb.org", "artworks.thetvdb.com")


def sanitize_art_url(thumb):
    """Return a safe public poster URL, or None."""
    if not thumb.startswith("https://") or "X-Plex-Token" in thumb:
        return None
    host = urllib.parse.urlparse(thumb).netloc
    if host not in ART_HOSTS and not host.endswith(".plex.tv"):
        return None
    # TMDB "original" images are huge; poster-sized is plenty for Discord.
    return thumb.replace("/t/p/original/", "/t/p/w342/")


def wsrv(url, params):
    return "https://wsrv.nl/?url=" + urllib.parse.quote(url, safe="") + params


POSTER_SIZE = 512
CORNER_RADIUS = 48  # ~8px at the size Discord's activity card renders

IMGBB_API = "https://api.imgbb.com/1/upload"


def make_rounded_poster(image_bytes):
    """Render the poster full-height on a transparent square canvas with
    rounded corners, so Discord's square activity tile shows a tall
    rounded poster like Crunchyroll's."""
    from PIL import Image, ImageDraw
    im = Image.open(io.BytesIO(image_bytes)).convert("RGBA")
    h = POSTER_SIZE
    w = max(1, round(im.width * h / im.height))
    if w > POSTER_SIZE:  # wide art: fit to width instead
        w = POSTER_SIZE
        h = max(1, round(im.height * POSTER_SIZE / im.width))
    im = im.resize((w, h), Image.LANCZOS)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1],
                                           radius=CORNER_RADIUS, fill=255)
    canvas = Image.new("RGBA", (POSTER_SIZE, POSTER_SIZE), (0, 0, 0, 0))
    canvas.paste(im, ((POSTER_SIZE - w) // 2, (POSTER_SIZE - h) // 2), mask)
    out = io.BytesIO()
    canvas.save(out, "PNG", optimize=True)
    return out.getvalue()


def upload_poster(cfg, mid, png):
    r = requests.post(IMGBB_API,
                      data={"key": cfg["imgbb_api_key"], "name": mid,
                            "image": base64.b64encode(png).decode()},
                      timeout=60)
    r.raise_for_status()
    j = r.json()
    if not j.get("success"):
        raise ValueError(f"imgbb refused the upload: {str(j)[:120]}")
    return j["data"]["image"]["url"]


def style_poster(cfg, mid, url):
    """Apply poster_style. Returns (final_url, cacheable)."""
    style = cfg["poster_style"]
    if url is None or style == "raw":
        return url, True
    if style == "square":
        return wsrv(url, "&w=512&h=512&fit=cover&a=attention"), True
    flat = wsrv(url, "&w=512&h=512&fit=contain&cbg=transparent&output=png")
    if style == "portrait_flat":
        return flat, True
    # portrait: rounded corners, rendered locally and uploaded once per title
    if not cfg["imgbb_api_key"].strip():
        log.info("no imgbb_api_key configured - using flat portrait")
        return flat, True
    try:
        art = requests.get(url, timeout=20)
        art.raise_for_status()
        return upload_poster(cfg, mid, make_rounded_poster(art.content)), True
    except Exception as e:
        log.warning("rounded poster for %s failed (%s) - using flat portrait", mid, e)
        return flat, False  # transient - retry on a later title change


def resolve_poster(cfg, item, cache):
    """Public, token-free poster URL via Plex's metadata service, or None."""
    mid = metadata_id(item)
    if not mid:
        return None
    if mid in cache.data:
        return cache.data[mid]

    url = None
    try:
        r = requests.get(PLEX_METADATA_API + mid,
                         headers=plex_headers(cfg), timeout=10)
        if r.ok:
            meta = r.json().get("MediaContainer", {}).get("Metadata", [])
            thumb = meta[0].get("thumb", "") if meta else ""
            url = sanitize_art_url(thumb)
            if thumb and not url:
                log.info("poster for %s rejected (unrecognized host): %s", mid, thumb)
        else:
            log.info("poster lookup for %s got HTTP %s", mid, r.status_code)
    except requests.RequestException as e:
        log.info("poster lookup failed: %s", e)
        return None  # transient - retry next time, don't cache

    final, cacheable = style_poster(cfg, mid, url)
    if cacheable:
        cache.data[mid] = final
        cache.save()
    return final


# ---------------------------------------------------------------- activity

def format_lines(item):
    """(details, state) - Crunchyroll style."""
    kind = item.get("type")
    if kind == "episode":
        season = item.get("parentIndex")
        episode = item.get("index")
        prefix = ""
        if season is not None and episode is not None:
            prefix = f"S{season} E{episode} - "
        elif episode is not None:
            prefix = f"E{episode} - "
        return item.get("grandparentTitle", "Plex"), prefix + item.get("title", "")
    if kind == "track":
        return item.get("title", "Plex"), item.get("grandparentTitle", "")
    # movie / clip
    year = item.get("year")
    return item.get("title", "Plex"), str(year) if year else "Movie"


def clock(ms):
    s = int(ms / 1000)
    h, m, s = s // 3600, s // 60 % 60, s % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def build_activity(cfg, item, poster_url):
    details, state = format_lines(item)
    player_state = item.get("Player", {}).get("state", "playing")
    paused = player_state != "playing"

    # No small play/pause icon: on Discord's square tile it lands on top of
    # the poster's corner. Paused state goes into the text instead.
    activity = {
        "type": ACTIVITY_TYPE.get(item.get("type"), 3),
        "details": details[:128],
        "assets": {
            "large_image": poster_url or "plex",
            "large_text": details[:128],
        },
        # Friends list shows "Watching <show>" instead of the app name.
        "status_display_type": 2,
    }
    if state:
        activity["state"] = state[:128]
    if paused:
        # Discord can't freeze a progress bar, so the paused position goes
        # into the text. Without a bar Discord shows its own timer, which
        # then simply counts how long you've been paused.
        offset_ms, duration_ms = item.get("viewOffset"), item.get("duration")
        where = "Paused"
        if offset_ms is not None and duration_ms:
            where = f"Paused at {clock(offset_ms)} / {clock(duration_ms)}"
        activity["state"] = (f"{where} · {state}" if state else where)[:128]

    if cfg["show_progress"] and not paused:
        offset_ms = item.get("viewOffset")
        duration_ms = item.get("duration")
        if offset_ms is not None and duration_ms:
            start = int(time.time() - offset_ms / 1000)
            activity["timestamps"] = {
                "start": start,
                "end": start + int(duration_ms / 1000),
            }

    if cfg["show_button"]:
        mid = metadata_id(item)
        if mid:
            activity["buttons"] = [
                {"label": "View on Plex", "url": PLEX_DISCOVER_URL + mid},
            ]

    return activity


def push_activity(ipc, activity):
    """Send the activity; strip newer fields if this Discord rejects them."""
    for strip in ((), ("status_display_type",), ("status_display_type", "buttons")):
        payload = {k: v for k, v in activity.items() if k not in strip}
        try:
            ipc.set_activity(payload)
            return
        except DiscordIPCError as e:
            if not ipc.connected or strip == ("status_display_type", "buttons"):
                raise
            log.warning("retrying without %s (%s)", strip or "extras", e)


# ---------------------------------------------------------------- main loop

def describe(item):
    details, state = format_lines(item)
    return f"{details} | {state}" if state else details


def run():
    cfg = load_config()
    cache = PosterCache(CACHE_PATH)
    ipc = DiscordIPC(cfg["discord_client_id"])

    log.info("Watching Plex for sessions%s ...",
             f" by {cfg['plex_username']}" if cfg["plex_username"].strip() else "")

    try:
        poll_loop(cfg, cache, ipc)
    except KeyboardInterrupt:
        log.info("Stopping - clearing presence.")
    finally:
        if ipc.connected:
            try:
                ipc.clear_activity()
            except DiscordIPCError:
                pass
            ipc.close()


def poll_loop(cfg, cache, ipc):
    last_signature = None
    servers, found_at = [], 0.0
    while True:
        if not servers or time.time() - found_at > REDISCOVER_SECONDS:
            try:
                servers = discover_servers(cfg)
            except requests.RequestException as e:
                log.warning("plex.tv unreachable: %s", e)
            found_at = time.time()

        try:
            item = get_now_playing(cfg, servers)
        except requests.RequestException as e:
            log.warning("Plex unreachable: %s", e)
            item = None
            found_at = 0.0  # look the servers up again next round

        try:
            if not ipc.connected:
                ipc.connect()
                last_signature = None
                log.info("Connected to Discord.")

            if item is None:
                if last_signature is not None:
                    ipc.clear_activity()
                    last_signature = None
                    log.info("Nothing playing - presence cleared.")
            else:
                poster = resolve_poster(cfg, item, cache) if cfg["show_posters"] else None
                activity = build_activity(cfg, item, poster)

                ts = activity.get("timestamps", {}).get("start", 0)
                static = json.dumps({k: v for k, v in activity.items()
                                     if k != "timestamps"}, sort_keys=True)
                paused = item.get("Player", {}).get("state", "playing") != "playing"
                new_static = last_signature is None or static != last_signature[0]
                changed = (new_static
                           or abs(ts - last_signature[1]) > 12)  # a real seek, not
                # Plex's chunky ~10s viewOffset reporting granularity
                if changed:
                    push_activity(ipc, activity)
                    last_signature = (static, ts)
                    if new_static:
                        log.info("Presence: %s%s", describe(item) + (" [paused]" if paused else ""),
                                 "" if poster or not cfg["show_posters"] else " (no poster found)")
        except DiscordIPCError as e:
            log.warning("Discord: %s", e)

        # Poll fast while something is on so pause/resume shows up quickly.
        time.sleep(cfg["active_poll_seconds"] if item else cfg["poll_seconds"])


def main():
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%H:%M:%S",
                        handlers=[
                            logging.StreamHandler(),
                            logging.FileHandler(
                                os.path.join(SCRIPT_DIR, "presence.log"),
                                encoding="utf-8"),
                        ])
    run()


if __name__ == "__main__":
    main()
