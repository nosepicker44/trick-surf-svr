#!/usr/bin/env python3
"""Download public CS:S leaderboard replays for a list of trick.surf trick links."""

import argparse
from contextlib import closing
from email.utils import parsedate_to_datetime
import os
import sqlite3
import gzip
import hashlib
import http.client
import json
import math
import re
import sys
import subprocess
import tempfile
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen

import tricksurf_maps

API = "https://api.trick.surf"


class Cooldown(OSError):
    """Another client or a previous batch received a server backoff response."""


def retry_delay(headers):
    value = headers.get("Retry-After", "") if headers else ""
    if not value:
        return 0
    try:
        seconds = int(value) if value.isdecimal() else parsedate_to_datetime(value).timestamp() - time.time()
        return max(0, math.ceil(seconds))
    except (ValueError, TypeError, OverflowError, OSError):
        return 0


class Api:
    """Serialize public API requests across editor and CLI processes in this user account."""

    INTERVAL = 3.0

    def __init__(self, cache_dir=None):
        base = os.getenv("LOCALAPPDATA" if os.name == "nt" else "XDG_CACHE_HOME")
        self.cache_dir = cache_dir or (Path(base or Path.home() / ".cache") / "tricksurf-svr")
        self.requests = self.hits = 0

    def _once(self, path, ttl, refresh=False):
        # An immediate transaction also coalesces concurrent requests for the
        # same metadata. No database or HTTP activity during offline playback.
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.cache_dir / "api.sqlite3", timeout=40)) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS pace (id INTEGER PRIMARY KEY, ready REAL, blocked REAL)")
            db.execute("CREATE TABLE IF NOT EXISTS metadata (path TEXT PRIMARY KEY, expires REAL, body BLOB)")
            try:
                now = time.time()
                if ttl and not refresh:
                    hit = db.execute("SELECT body FROM metadata WHERE path=? AND expires>?", (path, now)).fetchone()
                    if hit:
                        self.hits += 1
                        return json.loads(hit[0])
                ready, blocked = db.execute("SELECT ready,blocked FROM pace WHERE id=1").fetchone() or (0, 0)
                if blocked > now:
                    raise Cooldown(f"TrickSurf requested a pause. Retry in {math.ceil(blocked-now)} seconds.")
                if ready > now:
                    time.sleep(min(self.INTERVAL, ready - now))
                request = Request(API + path, headers={"User-Agent": "TrickSurf-SVR/1.1 (replay downloader)"})
                db.execute("INSERT OR REPLACE INTO pace VALUES (1, ?, 0)", (time.time()+self.INTERVAL,))
                self.requests += 1
                try:
                    with urlopen(request, timeout=30) as response:
                        data = response.read()
                except HTTPError as exc:
                    delay = retry_delay(exc.headers)
                    if exc.code in (401, 403, 429) or delay:
                        db.execute("UPDATE pace SET blocked=? WHERE id=1", (time.time() + (delay or 600),))
                    raise
                if not ttl:
                    return data
                if data.startswith(b"\x1f\x8b"):
                    data = gzip.decompress(data)
                result = json.loads(data)
                db.execute("DELETE FROM metadata WHERE expires<=?", (now,))
                db.execute("INSERT OR REPLACE INTO metadata VALUES (?,?,?)", (path, time.time()+ttl, data))
                return result
            finally:
                # Preserve the reservation and any server cooldown on failures.
                db.commit()

    def read(self, path, ttl=0, refresh=False):
        for attempt in range(3):
            try:
                return self._once(path, ttl, refresh)
            except sqlite3.Error as exc:
                raise Cooldown(f"TrickSurf request cache unavailable. Please retry later. {exc}") from exc
            except HTTPError as exc:
                if terminal_http_error(exc) or exc.code not in (502, 503, 504) or attempt == 2:
                    raise
                exc.close()
            except (URLError, TimeoutError, http.client.IncompleteRead):
                if attempt == 2:
                    raise
            time.sleep(3 * 2 ** attempt)

    def json(self, path, refresh=False):
        return self.read(path, ttl=60 if path.endswith("/records") else 3600, refresh=refresh)


def link_segments(line):
    url = urlsplit(line)
    match = re.fullmatch(r"/maps/([\w-]+)/tricks/([\w-]+)/?", unquote(url.path))
    if url.scheme not in ("http", "https") or url.netloc.lower() not in ("trick.surf", "www.trick.surf") or not match:
        raise ValueError("expected a trick.surf/maps/<map>/tricks/<trick> URL")
    return tuple(part.lower() for part in match.groups())


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    staging = Path(tmp.name)
    try:
        with tmp:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        staging.replace(path)
    finally:
        staging.unlink(missing_ok=True)


def folder_label(value):
    # The enclosing directory also carries an ID. Keep Windows names short and portable.
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip()[:34].rstrip(". ")


def replay_rows(data):
    """Stream through one gzip member or plain text, keeping at most one partial row."""

    def blocks():
        stream = zlib.decompressobj(16 + zlib.MAX_WBITS) if data.startswith(b"\x1f\x8b") else None
        for offset in range(0, len(data), 65536):
            block = data[offset : offset + 65536]
            if not stream:
                yield block
                continue
            while block:
                yield stream.decompress(block, 65536)
                if stream.unused_data:
                    raise ValueError("unexpected data after gzip replay")
                block = stream.unconsumed_tail
        if stream and not stream.eof:
            raise ValueError("incomplete gzip replay")

    pending = b""
    for block in blocks():
        rows = (pending + block).split(b"\n")
        if any(len(row) > 65536 for row in rows):
            raise ValueError("oversized replay row")
        pending = rows.pop()
        yield from rows
    if pending:
        yield pending


def replay_number(value, single=False):
    # Match std::from_chars in the portable loader. Python float() also
    # accepts underscores, vertical whitespace and silent underflow to zero.
    token = value.strip(b" \t\r")
    if b"_" in token or b"\v" in token or b"\f" in token:
        raise ValueError("invalid number")
    number = float(token)
    if not math.isfinite(number):
        raise ValueError("nonfinite number")
    if number == 0 and re.search(rb"[1-9]", re.split(rb"[Ee]", token, maxsplit=1)[0]):
        raise ValueError("numeric underflow")
    if single and number and not 2**-150 < abs(number) <= 3.402823466385289e38:
        raise ValueError("value outside float range")
    return number


def valid_replay(data):
    """Check the complete 100 Hz recording, including the inclusive timed bounds."""
    try:
        rows = replay_rows(data)
        head = next(rows).split(b"|", 4)
        if len(head) < 4 or not all(
            re.fullmatch(rb"\+?[0-9]+(?:\.0+)?", v.strip(b" \t\r")) for v in head[:2]
        ):
            return False
        start, end = (int(v.partition(b".")[0]) for v in head[:2])
        if not 0 <= start <= end or replay_number(head[2]) < 0:
            return False
        replay_number(head[3])
        count = 0
        for count, line in enumerate(rows, 1):
            fields = line.split(b"|", 6)
            if len(fields) < 6:
                return False
            for value in fields[:5]:
                replay_number(value, single=True)
            buttons = fields[5].strip(b" \t\r").removeprefix(b"+")
            if not buttons.isdigit() or int(buttons) > 0xFFFFFFFF:
                return False
        return end < count
    except (ValueError, StopIteration, zlib.error):
        return False


def leaderboard_fields(row, token):
    kinds = [kind for kind in ('time', 'speed') if token == row.get(kind + '_replay')]
    return dict(
        kinds=kinds,
        style=row.get('style_id'),
        repetition=row.get('repetition'),
        results={
            k: dict(
                rank=row.get(k + '_rank'),
                duration=row.get(k + '_duration'),
                speed=row.get(k + '_enter_velocity'),
                date=row.get(k + '_date'),
            )
            for k in kinds
        },
    )


def download_record(api, output, map_name, bsp, trick, row, token):
    if not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,119}", token) or token.endswith("."):
        raise ValueError(f"invalid replay filename {token!r}")
    filename = token if token.lower().endswith(".replay") else token + ".replay"
    # Prefix the filename on disk only for reserved Windows device names.
    if re.fullmatch(r"CON|PRN|AUX|NUL|(?:COM|LPT)[1-9]", filename.partition(".")[0], re.I):
        filename = "_" + filename
    player = row.get("player") or {}
    player_id = int(row["player_id"])
    name = player.get("name") or f"Player {player_id}"
    # Give each replay its own sidecar, including a player's separate time and speed runs.
    record_id = token[:-7] if token.lower().endswith(".replay") else token + " (bare ID)"
    directory = (output / "replays" / map_name / f"{int(trick['id'])}-{folder_label(trick['name'])}"
                 / f"{player_id}-{folder_label(name)}-{record_id}")
    replay = directory / filename
    sidecar = directory / "record.json"
    relative = replay.relative_to(output).as_posix()
    replay_url = "/replays/" + quote(token, safe="")
    digest = None
    if replay.is_file() and sidecar.is_file():
        try:
            prior = json.loads(sidecar.read_text(encoding="utf-8"))
        except (ValueError, UnicodeError):
            prior = None
        if isinstance(prior, dict) and prior.get("replay_url") == API + replay_url:
            with replay.open("rb") as file:
                existing = hashlib.file_digest(file, "sha256").hexdigest()
            if existing == prior.get("sha256") and valid_replay(replay.read_bytes()):
                digest = existing
    cached = digest is not None
    if not cached:
        data = api.read(replay_url)
        if not valid_replay(data):
            raise ValueError(f"{token}: response is not a readable TrickSurf replay")
        digest = hashlib.sha256(data).hexdigest()
        save(replay, data)
    record = {"trick": trick["name"], "player": name, "map": map_name, "bsp": bsp, "trick_id": int(trick["id"]),
              "player_id": player_id, "replay_path": relative, "replay_url": API + replay_url, "sha256": digest}
    record.update(leaderboard_fields(row, token))
    record['downloaded'] = (prior.get('downloaded') if cached else None) or datetime.fromtimestamp(
        replay.stat().st_mtime, timezone.utc
    ).isoformat(timespec='seconds')
    metadata = (json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if not cached or sidecar.read_bytes() != metadata:
        save(sidecar, metadata)
    return relative, cached


def report_error(context, exc):
    if isinstance(exc, HTTPError):
        message = f"HTTP {exc.code} {exc.reason}"
        try:
            detail = json.loads(exc.read(1024)).get("error")
            if detail:
                message += f" ({detail})"
        except (ValueError, AttributeError):
            pass
        if exc.headers and exc.headers.get("Retry-After"):
            message += f"; Retry-After: {exc.headers['Retry-After']}"
    else:
        message = str(exc)
    print(f"{context}: {message}", file=sys.stderr)


def terminal_http_error(exc):
    return isinstance(exc, Cooldown) or (isinstance(exc, HTTPError) and
            (exc.code in (401, 403, 429) or bool(exc.headers and exc.headers.get("Retry-After"))))


def run(links, output, api, catalog=None):
    if catalog is None:
        catalog = tricksurf_maps.read_catalog()
    if links.resolve() in {(output / name).resolve() for name in ("playlist.txt", "playlist.partial.txt")}:
        raise ValueError("choose a separate links filename or output directory to preserve your input")
    entries = {}
    errors = 0
    for n, line in enumerate(links.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            entries.setdefault(link_segments(line), n)
        except ValueError as exc:
            report_error(f"{links}:{n}", exc)
            errors += 1
    if not entries:
        raise ValueError(f"{links}: no valid trick links")

    maps = api.json("/maps")
    if not isinstance(maps, list):
        raise ValueError("expected the public map index to be a list")
    by_id = {int(m["id"]): m["name"] for m in maps}
    by_segment = {name.lower(): i for i, name in by_id.items()}
    by_segment.update({str(i): i for i in by_id})
    playlist = []
    seen_tricks = set()
    downloaded = reused = 0
    for (map_ref, slug), n in entries.items():
        context = f"{links}:{n} ({map_ref}/{slug})"
        try:
            if map_ref not in by_segment:
                raise ValueError(f"unknown map {map_ref!r}")
            resolved = api.json(f"/resolve/maps/{by_segment[map_ref]}/tricks/{quote(slug, safe='')}")
            map_id, trick_id = int(resolved["map_id"]), int(resolved["id"])
            if (map_id, trick_id) in seen_tricks:
                continue
            map_name = by_id[map_id]
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,127}", map_name):
                raise ValueError(f"unsupported BSP stem {map_name!r}")
            bsp = catalog[map_name]["bsp"] if map_name in catalog else map_name
            base = f"/games/1/maps/{map_id}/tricks/{trick_id}"
            trick = api.json(base)
            if int(trick["id"]) != trick_id or not trick["name"]:
                raise ValueError("missing trick metadata")
            # The unfiltered records endpoint returns all styles, repetitions and ranks in one array.
            rows = api.json(base + "/records")
            if not isinstance(rows, list):
                raise ValueError("expected a list of leaderboard records")
            print(f"{map_name} / {trick['name']}: reading replays from {len(rows)} leaderboard rows.", flush=True)
            seen_files = set()
            for row in rows:
                for kind in ("time_replay", "speed_replay"):
                    token = row.get(kind)
                    if not token or token in seen_files:
                        continue
                    seen_files.add(token)
                    try:
                        path, cached = download_record(api, output, map_name, bsp, trick, row, token)
                    except (OSError, ValueError, KeyError, http.client.HTTPException) as exc:
                        if terminal_http_error(exc):
                            raise
                        report_error(f"{context} {token}", exc)
                        errors += 1
                        continue
                    playlist.append(f"{bsp}|{path}\n")
                    if cached:
                        reused += 1
                    else:
                        downloaded += 1
                        print(f"  Saved {path}", flush=True)
            print(f"{map_name} / {trick['name']}: {len(seen_files)} distinct replay(s) listed.", flush=True)
            seen_tricks.add((map_id, trick_id))
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as exc:
            report_error(context, exc)
            errors += 1
            if terminal_http_error(exc):
                break

    # Keep a previous complete list available if a later run is interrupted or partially fails.
    if not playlist and not errors:
        report_error("Download", ValueError("No playable replays. The previous playlist was kept."))
        errors += 1
    if playlist:
        target = output / ("playlist.partial.txt" if errors else "playlist.txt")
        save(target, "".join(playlist).encode("utf-8"))
        print(f"Playlist: {target}")
    print(f"{downloaded} downloaded, {reused} reused, {errors} error(s).")
    return int(bool(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("links", type=Path, help="UTF-8 file with one trick link per line; # starts a comment line")
    parser.add_argument("-o", "--output", type=Path, default=Path("tricksurf-downloads"),
                        help="destination for replay files, credits and playlist (default: %(default)s)")
    parser.add_argument("--render", type=Path, metavar="MOVIE", help="render on Windows to a new MP4 (H.264) or MOV (DNxHR) with the installed profile")
    args = parser.parse_args()
    try:
        if args.render:
            movie = tricksurf_maps.movie_destination(args.render)
            from editor_core import find_game
            game = find_game()
        catalog = tricksurf_maps.read_catalog()
        api = Api()
        status = run(args.links, args.output, api, catalog)
        print(f"{api.requests} API requests, {api.hits} cached lookups.")
        if status == 0 and args.render:
            tricksurf_maps.render_job(game, movie, args.output / "playlist.txt", catalog)
        return status
    except (OSError, EOFError, ValueError, KeyError, TypeError, subprocess.CalledProcessError, http.client.HTTPException) as exc:
        report_error("Job stopped", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
