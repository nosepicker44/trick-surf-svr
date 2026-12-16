import contextlib
import gzip
import io
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError

from tricksurf import downloads as downloader


class SampleApi:
    def __init__(self):
        self.files = []
        self.tricks = []
        self.payload = b"0|1|0.01|100\n1|2|3|4|5|0\n2|3|4|5|6|1"
        self.data = {"a.replay": gzip.compress(self.payload), "b.replay": self.payload, "c.replay": self.payload}

    def json(self, path):
        if path == "/maps":
            return [{"id": 9, "name": "tsurf_concretejungle"}, {"id": 2, "name": "tsurf_ski_2"}]
        if path.startswith("/resolve/"):
            if path == "/resolve/maps/9/tricks/fish":
                return {"map_id": 9, "id": 17}
            if path == "/resolve/maps/2/tricks/til-death":
                return {"map_id": 2, "id": 20}
        base = "/games/1/maps/9/tricks/17"
        if path == base:
            self.tricks.append(path)
            return {"id": 17, "name": "!fish"}
        if path == "/games/1/maps/2/tricks/20":
            return {"id": 20, "name": "'Til Death"}
        row = {"player_id": 81, "player": {"name": "M/雪"}, "style_id": 1, "repetition": 1}
        if path == base + "/records":
            return [dict(row, time_replay="a.replay", speed_replay="a.replay"),
                    dict(row, time_replay="", speed_replay="b.replay", style_id=2, repetition=3),
                    dict(row, time_replay=None, speed_replay="")]
        if path == "/games/1/maps/2/tricks/20/records":
            return [dict(row, time_replay="c.replay", speed_replay=None)]
        raise AssertionError(path)

    def read(self, path):
        name = path.removeprefix("/replays/")
        self.files.append(name)
        return self.data[name]


class DownloaderTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.out = Path(self.temp.name) / "out"
        self.links = Path(self.temp.name) / "links.txt"
        self.links.write_text("\ufeff  # notes\r\n\r\n https://trick.surf/maps/tsurf_concretejungle/tricks/fish \r\n"
                             "https://trick.surf/maps/tsurf_concretejungle/tricks/fish/?view=records\n"
                             "https://trick.surf/maps/tsurf_ski_2/tricks/til-death\n", encoding="utf-8")
        self.api = SampleApi()

    def download(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return downloader.run(self.links, self.out, self.api)

    def test_invalid_later_row_and_repair_matching_corrupt_cache(self):
        invalid = self.api.payload + b'\n3|4|5|bad|2|8'
        for data in (
            invalid,
            gzip.compress(invalid),
            gzip.compress(self.api.payload)[:-2],
            self.api.payload + b'\n3|4|5|1|2|4294967296',
            self.api.payload + b'\n3|4|5|1|nan|2',
        ):
            self.assertFalse(downloader.valid_replay(data))
        self.assertEqual(self.download(), 0)
        path = next(self.out.rglob('a.replay'))
        metadata = path.with_name('record.json')
        record = json.loads(metadata.read_text(encoding='utf-8'))
        self.assertEqual(record['kinds'], ['time', 'speed'])
        self.assertEqual((record['style'], record['repetition']), (1, 1))
        self.assertTrue(record['downloaded'])
        path.write_bytes(invalid)
        record['sha256'] = hashlib.sha256(invalid).hexdigest()
        metadata.write_text(json.dumps(record))
        self.api.files.clear()
        self.assertEqual(self.download(), 0)
        self.assertEqual(self.api.files, ['a.replay'])
        self.assertEqual(path.read_bytes(), self.api.data['a.replay'])

    def test_full_stream_and_numeric_limits(self):
        large = self.api.payload + b"\r\n+1.5|1e-6|1|1|1|+128|0|1|1|0" * 14000
        for packed in (large, gzip.compress(large)):
            self.assertTrue(downloader.valid_replay(packed))
        for bad in (b"\v1", b"2_2", b"4e38", b"1e-60", b"-Inf", b"\xff"):
            row = b"\n" + bad + b"|2|3|4|5|6"
            self.assertFalse(downloader.valid_replay(self.api.payload + row))
        for bad in (
            b"",
            gzip.compress(large)[:-1],
            gzip.compress(large) + b"junk",
            gzip.compress(large + b"\n6|4|3|2|1|oops"),
            self.api.payload + b"x" * 65536,
        ):
            self.assertFalse(downloader.valid_replay(bad))

    def test_empty_leaderboard_preserves_complete_playlist(self):
        self.assertEqual(self.download(), 0)
        path = self.out / 'playlist.txt'
        original = path.read_bytes()
        read = self.api.json
        self.api.json = lambda name: [] if name.endswith('/records') else read(name)
        self.assertNotEqual(self.download(), 0)
        self.assertEqual(original, path.read_bytes())

    def test_order_credits_dedup_and_resume(self):
        self.assertEqual(self.download(), 0)
        self.assertEqual(self.api.files, ["a.replay", "b.replay", "c.replay"])
        self.assertEqual(len(self.api.tricks), 1)
        rows = (self.out / "playlist.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual([line.split("|")[0] for line in rows], ["tsurf_concretejungle_b16"]*2 + ["tsurf_ski_2_gxds06_fix"])
        files = [self.out / line.split("|")[1] for line in rows]
        self.assertEqual(len({p.parent for p in files}), 3)
        for p in files:
            record = json.loads((p.parent / "record.json").read_text(encoding="utf-8"))
            self.assertEqual(record["player"], "M/雪")
            self.assertEqual(record["replay_path"], p.relative_to(self.out).as_posix())
            self.assertEqual(p.read_bytes(), self.api.data[p.name])
        self.api.files.clear()
        self.assertEqual(self.download(), 0)
        self.assertEqual(self.api.files, [])
        files[0].write_bytes(b"truncated")
        self.assertEqual(self.download(), 0)
        self.assertEqual(self.api.files, ["a.replay"])

    def test_partial_failure_preserves_complete_playlist(self):
        self.out.mkdir()
        complete = self.out / "playlist.txt"
        complete.write_bytes(b"last complete run")
        self.api.data["a.replay"] = b"<html>upstream failure</html>"
        self.assertEqual(self.download(), 1)
        self.assertEqual(complete.read_bytes(), b"last complete run")
        self.assertFalse(any(self.out.rglob("a.replay")))
        self.assertEqual(len((self.out / "playlist.partial.txt").read_text(encoding="utf-8").splitlines()), 2)

    def test_access_or_rate_limit_stops_the_batch(self):
        def denied(path):
            self.api.files.append(path)
            raise HTTPError(path, 429, "Too Many Requests", {}, io.BytesIO(b""))
        self.api.read = denied
        self.assertEqual(self.download(), 1)
        self.assertEqual(self.api.files, ["/replays/a.replay"])
        self.assertFalse((self.out / "playlist.txt").exists())

    def test_only_trick_links_are_accepted(self):
        for link in ("https://elsewhere.example/maps/m/tricks/t", "https://trick.surf/maps/m/tricks/a%2Fb",
                     "https://trick.surf@elsewhere.example/maps/m/tricks/t"):
            with self.subTest(link=link), self.assertRaises(ValueError):
                downloader.link_segments(link)


class TrafficTests(unittest.TestCase):
    """Exercise the real transport, disk cache and delays without calling TrickSurf."""
    def setUp(self):
        from unittest.mock import patch
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cache = Path(self.temp.name) / 'cache'
        self.clock = 1200000000.0
        self.requests = []
        self.fixture = SampleApi()
        self.responses = []
        self.api = downloader.Api(self.cache)
        for target, func in [('time.time', lambda: self.clock), ('time.sleep', self.advance), ('urlopen', self.respond)]:
            hook = patch('tricksurf.downloads.' + target, side_effect=func)
            hook.start()
            self.addCleanup(hook.stop)

    def advance(self, seconds):
        self.clock += seconds

    def respond(self, request, timeout):
        path = request.full_url.removeprefix(downloader.API)
        self.requests.append((self.clock, path))
        if self.responses:
            error = self.responses.pop(0)
            if isinstance(error, HTTPError):
                self.addCleanup(error.close)
            raise error
        if path.startswith('/replays/'):
            return io.BytesIO(self.fixture.read(path))
        if path == '/games/1/maps/9/tricks':
            return io.BytesIO(b'[{"name":"!fish","id":17,"tier":7}]')
        return io.BytesIO(json.dumps(self.fixture.json(path)).encode())

    def test_browse_and_repeat_across_processes(self):
        from tricksurf.core import Library
        for _ in range(2):
            library = Library(downloader.Api(self.cache))
            library.fetch_maps()
            library.tricks('tsurf_concretejungle')
            result = library.records('tsurf_concretejungle', 17)
            self.assertEqual(len(result[2]), 2)
        self.assertEqual([p for _,p in self.requests],
                         ['/maps','/games/1/maps/9/tricks','/games/1/maps/9/tricks/17/records'])
        self.advance(61)
        library.fetch_maps()
        library.tricks('tsurf_concretejungle')
        library.records('tsurf_concretejungle', 17)
        self.assertEqual(len(self.requests), 4)
        self.assertTrue(self.requests[-1][1].endswith('/records'))

    def test_refresh_bypasses_only_cache_and_obeys_shared_pacing(self):
        api = downloader.Api(self.cache)
        path = '/games/1/maps/9/tricks/17/records'
        first = api.json(path)
        self.assertEqual(api.json(path), first)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(api.json(path, refresh=True), first)
        self.assertEqual(len(self.requests), 2)
        self.assertGreaterEqual(self.requests[1][0] - self.requests[0][0], api.INTERVAL)
        self.responses.append(HTTPError('url', 429, 'pause', {'Retry-After': '120'}, None))
        with self.assertRaises(HTTPError):
            api.json(path, refresh=True)
        second = downloader.Api(self.cache)
        with self.assertRaises(downloader.Cooldown):
            second.json(path, refresh=True)
        self.assertEqual(second.json(path), first)

    def test_cli_repeat_reuses_replays_and_metadata(self):
        links = self.cache.parent / 'links.txt'
        links.write_text('https://trick.surf/maps/tsurf_concretejungle/tricks/fish\n')
        with contextlib.redirect_stdout(io.StringIO()):
            for _ in range(2):
                self.assertEqual(0,downloader.run(links, self.cache.parent / 'out', downloader.Api(self.cache)))
        self.assertEqual(len(self.requests), 6)
        self.assertEqual(self.fixture.files,['a.replay','b.replay'])

    def test_shared_pacing_and_transient_retries(self):
        self.responses = [HTTPError('test',503,'Unavailable',{},io.BytesIO()), downloader.URLError('network')]
        self.api.json('/maps')
        downloader.Api(self.cache).read('/replays/a.replay')
        times = [t for t,_ in self.requests]
        self.assertEqual(len(times),4)
        self.assertGreaterEqual(times[2]-times[1],6)
        self.assertTrue(all(b-a >= 3 for a,b in zip(times,times[1:])))

    def test_rate_limit_persists_and_does_not_block_cache_hits(self):
        from email.utils import formatdate
        self.api.json('/maps')
        for headers, delay in [({'Retry-After':'17'},17), ({},600),
                               ({'Retry-After':formatdate(self.clock+700,usegmt=True)},None)]:
            self.responses = [HTTPError('test',429,'Too Many Requests',headers,io.BytesIO())]
            with self.assertRaises(HTTPError):
                self.api.read('/replays/a.replay')
            n = len(self.requests)
            second = downloader.Api(self.cache)
            self.assertTrue(second.json('/maps'))
            self.advance((delay or downloader.retry_delay(headers))-1)
            with self.assertRaises(downloader.Cooldown):
                second.read('/replays/b.replay')
            self.assertEqual(len(self.requests),n)
            self.advance(2)
            second.read('/replays/b.replay')
            self.assertEqual(len(self.requests),n+1)

    def test_503_with_retry_after_stops_immediately(self):
        self.responses = [HTTPError('test',503,'Busy',{'Retry-After':'90'},io.BytesIO())]
        with self.assertRaises(HTTPError):
            self.api.json('/maps')
        with self.assertRaises(downloader.Cooldown):
            self.api.json('/maps')
        self.assertEqual(len(self.requests),1)
