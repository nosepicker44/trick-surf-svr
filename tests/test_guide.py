"""Check offline guides and local documentation links without network access."""
from base64 import b64decode
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import tempfile
import unittest
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt

from tools import build_guide as guide, package


class Page(HTMLParser):
    def __init__(self, content):
        super().__init__()
        self.ids, self.links, self.chapters, self.players = [], [], [], []
        self.captions = []
        self.feed(content)
        self.links.extend(re.findall(r'url\("([^"]+)"\)', content))

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        self.ids.extend(v for k, v in attrs if k == 'id')
        if tag == 'track' and values.get('kind') == 'captions':
            self.captions.append(values)
            return
        self.links.extend(v for k, v in attrs if k in ('href', 'src', 'poster'))
        if tag == 'video':
            self.players.append(values)
        if 'data-time' in values:
            self.chapters.append((int(values['data-time']), values['href']))


class GuideTest(unittest.TestCase):
    def check_page(self, include_video):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'Offline guide #1 – Zoë.html'
            guide.build_guide(path, include_video)
            content = path.read_text(encoding='utf-8')
        page = Page(content)
        self.assertNotIn('@@', content)
        self.assertEqual(len(set(page.ids)), len(page.ids))
        self.assertTrue({'start', 'editing', 'downloads', 'defaults', 'rendering', 'customization'} <= set(page.ids))
        self.assertIn('examples/double-run.svrproject', page.links)
        for link in page.links:
            url = urlsplit(link)
            self.assertFalse(url.scheme or url.netloc or url.path.startswith('/'), link)
            if not url.path:
                self.assertIn(url.fragment, page.ids)
            elif url.path != package.TUTORIAL:
                self.assertIn(url.path, package.APP_FILES)
                self.assertTrue((guide.ROOT / url.path).is_file(), link)
        catalog = json.loads((guide.ROOT / 'maps/catalog.json').read_text(encoding='utf-8'))
        for name, entry in catalog.items():
            self.assertIn(f'<td><code>{name}</code></td>\n<td><code>{entry["bsp"]}</code></td>\n'
                          f'<td>{entry["author"]}</td>', content)
        return content, page

    def test_source_guide_is_current_and_video_free(self):
        content, page = self.check_page(False)
        self.assertEqual(content, (guide.ROOT / package.GUIDE).read_text(encoding='utf-8'))
        self.assertFalse(page.players or page.chapters or page.captions)
        self.assertNotIn(package.TUTORIAL, content)

    def test_app_guide_has_one_player_and_all_chapters(self):
        content, page = self.check_page(True)
        self.assertEqual(len(page.players), 1)
        self.assertEqual(page.players[0]['src'], package.TUTORIAL)
        self.assertIn('controls', page.players[0])
        self.assertEqual(page.players[0]['poster'], 'docs/images/tutorial.jpg')
        self.assertIn('Two runs, one movie', page.players[0]['aria-label'])
        self.assertIn('Watch tutorial · 2:40', content)
        self.assertEqual(len(page.captions), 1)
        self.assertEqual(page.captions[0]['srclang'], 'en')
        prefix, encoded = page.captions[0]['src'].split(',', 1)
        self.assertEqual(prefix, 'data:text/vtt;base64')
        self.assertEqual(b64decode(encoded, validate=True), guide.CAPTIONS.read_bytes())
        self.assertEqual(page.chapters, [(t, f'{package.TUTORIAL}#t={t}')
                                         for t in (0, 6, 14, 24, 34, 45, 56, 67, 76, 91, 104, 117, 132, 144)])

    def test_markdown_files_and_fragments(self):
        md = MarkdownIt('commonmark').enable('table')
        for doc in [*guide.ROOT.glob('*.md'), *guide.DOCS.glob('*.md')]:
            for token in md.parse(doc.read_text(encoding='utf-8')):
                for item in token.children or []:
                    link = item.attrGet('href') or item.attrGet('src')
                    if not link:
                        continue
                    url = urlsplit(link)
                    if url.scheme in ('http', 'https'):
                        continue
                    path = (doc.parent / unquote(url.path)).resolve() if url.path else doc
                    with self.subTest(file=doc.name, link=link):
                        self.assertTrue(path.is_relative_to(guide.ROOT) and path.is_file())
                        if url.fragment:
                            content = path.read_text(encoding='utf-8')
                            if path.suffix == '.html':
                                ids = Page(content).ids
                            else:
                                ids = [guide.slug(h) for h in re.findall(r'^#+ (.+)$', content, re.MULTILINE)]
                            self.assertIn(url.fragment, ids)
