#!/usr/bin/env python3
"""Merge several YouTube Music playlists into one new, private playlist,
without duplicates.

  ytm-merge-playlists.py --name "My mix" PLAYLIST [PLAYLIST ...]            # dry run
  ytm-merge-playlists.py --name "My mix" PLAYLIST [PLAYLIST ...] --apply    # create it

PLAYLIST is a playlist link, a list= id (PL...) or a browse id (VLPL...).
Tracks come in the order of the playlists. A track is a duplicate if the same
video appears again, or if another video has the same title and artist
(ignoring "(...)" and "[...]" parts).

Nothing is changed in your account without --apply. --apply runs on the
Lyrion server: it uses the login saved in the plugin's settings (needs the
ytmusicapi package, as ytm-import-playlist.py does) and creates a PRIVATE
playlist. The playlists are read through the plugin's helper on
127.0.0.1:9876 (--proxy to change).
"""
import argparse
import json
import re
import sys
import unicodedata
import urllib.parse
import urllib.request

PLUGIN_DIR = "/var/lib/squeezeboxserver/cache/InstalledPlugins/Plugins/YouTubeMusic"


def browse_id(s):
    m = re.search(r"list=([A-Za-z0-9_-]+)", s)
    s = m.group(1) if m else s.strip()
    return s if s.startswith("VL") else "VL" + s


def fetch(proxy, bid):
    url = f"{proxy}/playlist?" + urllib.parse.urlencode({"browseId": bid})
    d = json.loads(urllib.request.urlopen(url, timeout=90).read())
    return d.get("items") or []


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").lower()
    s = re.sub(r"\(.*?\)|\[.*?\]", " ", s)
    return " ".join(re.sub(r"[^\w ]", " ", s).split())


def merge(lists):
    seen_ids, seen_keys, merged, dropped = set(), set(), [], []
    for tracks in lists:
        for t in tracks:
            vid = t.get("videoId")
            if not vid:
                continue
            key = (norm(t.get("title")), norm(t.get("artist")))
            if vid in seen_ids or key in seen_keys:
                dropped.append(t)
                continue
            seen_ids.add(vid)
            seen_keys.add(key)
            merged.append(t)
    return merged, dropped


def signed_in(plugin_dir, lms):
    sys.path.insert(0, plugin_dir)
    import ytmproxy
    body = json.dumps({"id": 1, "method": "slim.request",
                       "params": ["", ["pref", "plugin.youtubemusic:ytm_cookie", "?"]]}).encode()
    req = urllib.request.Request(lms + "/jsonrpc.js", data=body, headers={"Content-Type": "application/json"})
    raw = (json.loads(urllib.request.urlopen(req, timeout=30).read()).get("result") or {}).get("_p2") or ""
    if not raw.strip():
        sys.exit("No YouTube Music headers saved in the plugin settings.")
    from ytmusicapi import YTMusic, setup
    return YTMusic(setup(headers_raw=ytmproxy._normalize_pasted_headers(raw)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("playlists", nargs="+")
    ap.add_argument("--name", required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--proxy", default="http://127.0.0.1:9876")
    ap.add_argument("--plugin-dir", default=PLUGIN_DIR)
    ap.add_argument("--lms", default="http://127.0.0.1:9000")
    a = ap.parse_args()

    lists = []
    for p in a.playlists:
        items = fetch(a.proxy, browse_id(p))
        print(f"{p}: {len(items)} tracks")
        lists.append(items)
    merged, dropped = merge(lists)
    print(f"\n{sum(map(len, lists))} tracks -> {len(merged)} after removing {len(dropped)} duplicates")
    for t in dropped:
        print(f"  duplicate: {t.get('title')} - {t.get('artist')}")

    if not a.apply:
        print(f"\nDry run: would create private playlist '{a.name}' with {len(merged)} tracks. Nothing changed.")
        return

    yt = signed_in(a.plugin_dir, a.lms)
    pid = yt.create_playlist(a.name, "Merged from several playlists", privacy_status="PRIVATE")
    if not isinstance(pid, str):
        sys.exit(f"Creating the playlist failed: {pid}")
    ids = [t["videoId"] for t in merged]
    for i in range(0, len(ids), 50):                       # in batches, in order
        res = yt.add_playlist_items(pid, ids[i:i + 50], duplicates=True)
        if not (isinstance(res, dict) and "SUCCEEDED" in str(res.get("status", ""))):
            sys.exit(f"Adding tracks failed after {i}: {res}")
    print(f"\nCreated private playlist '{a.name}' with {len(ids)} tracks: https://music.youtube.com/playlist?list={pid}")
    print("(It appears under My Library > My Playlists in Lyrion within 10 minutes.)")


if __name__ == "__main__":
    main()
