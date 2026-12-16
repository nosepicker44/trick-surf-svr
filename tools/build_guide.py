"""Generate the local desktop guide. Only app packages include the movie."""
from base64 import b64encode
import re
from html import escape
from pathlib import Path

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / 'docs'
VIDEO = 'docs/TrickSurf-SVR-Tutorial.mp4'
CAPTIONS = DOCS / 'TrickSurf-SVR-Tutorial.en.vtt'
CHAPTER_SECONDS = (0, 8, 20, 32, 42, 56, 74, 86, 98, 111, 123, 136, 147, 165)


def slug(title):
    return re.sub('[^a-z0-9]+', '-', title.lower()).strip('-')


def sections(filename):
    text = (DOCS / filename).read_text(encoding='utf-8')
    chunks = re.split(r'^## (.+)$', text, flags=re.MULTILINE)
    return dict(zip(chunks[1::2], chunks[2::2]))


def tutorial(body, include_video):
    """Keep one chapter list for the written walkthrough and player controls."""
    times = []

    def timestamp(match):
        start = int(match[1]) * 60 + int(match[2])
        times.append(start)
        if not include_video:
            return match[0]
        return (f'<td><a class="jump" data-time="{start}" href="{VIDEO}#t={start}" '
                f'aria-label="Play from {match[1]}:{match[2]}">▶ {match[1]}:{match[2]}</a></td>')

    body = re.sub(r'<td>(\d+):(\d\d)</td>', timestamp, body)
    if tuple(times) != CHAPTER_SECONDS:
        raise ValueError('Tutorial timestamps do not match the chaptered MP4.')
    if include_video:
        # A local file:// guide cannot reliably load a separate WebVTT track.
        captions = b64encode(CAPTIONS.read_bytes()).decode('ascii')
        intro = (f'<video controls playsinline preload="metadata" src="{VIDEO}" '
                 'poster="docs/images/tutorial.jpg" aria-label="Replay to MP4, TrickSurf Studio walkthrough">'
                 f'<track kind="captions" srclang="en" label="English" src="data:text/vtt;base64,{captions}">'
                 '</video>'
                 f'<p class="caption">Select a time below to play that chapter or '
                 f'<a href="{VIDEO}">open the original MP4</a>.</p>')
    else:
        intro = '<p class="caption">This source edition includes the written walkthrough. Both app releases include the three-minute video.</p>'
    return body.replace('<table>', intro + '\n<table>', 1)


def build_guide(output: Path, include_video: bool = False):
    md = MarkdownIt('commonmark', {'html': False}).enable('table')
    navigation, articles = [], []
    for i, (title, text) in enumerate(sections('GUIDE.md').items(), 1):
        anchor = slug(title)
        # The source links to the developer reference. Bring the two lookup tables
        # into the reader so the apps need no second manual or Markdown viewer.
        if anchor == 'advanced':
            text = text.replace('(RENDERING.md#per-clip-settings-reference)', '(#per-clip-settings-reference)')
            text = text.replace('(MAPS.md)', '(#map-names-and-credits)')
            settings = sections('RENDERING.md')['Per-clip settings reference']
            maps = (DOCS / 'MAPS.md').read_text(encoding='utf-8')
            table = '\n'.join(line for line in maps.splitlines() if line.startswith('|'))
            text += '\n### Per-clip settings reference\n' + settings + '\n### Map names and credits\n\n' + table
        tokens = md.parse(text)
        for n, token in enumerate(tokens):
            if token.type == 'heading_open':
                token.attrSet('id', slug(tokens[n + 1].content))
            for item in token.children or []:
                if item.type == 'image':
                    item.attrSet('src', 'docs/' + item.attrGet('src'))
                if item.type == 'link_open' and item.attrGet('href').startswith('../'):
                    item.attrSet('href', item.attrGet('href')[3:])
        body = md.renderer.render(tokens, md.options, {})
        if anchor == 'tutorial':
            body = tutorial(body, include_video)
        body = body.replace('<table>', '<div class="table"><table>').replace('</table>', '</table></div>')
        label = escape(title)
        navigation.append(f'<a href="#{anchor}"><span>{i:02}</span>{label}</a>')
        articles.append(f'<section id="{anchor}"><h2><span>{i:02}</span>{label}</h2>\n{body}</section>')
    template = (DOCS / 'guide.html.in').read_text(encoding='utf-8')
    page = (template.replace('@@NAV@@', '\n'.join(navigation))
            .replace('@@ACTION@@', 'Watch tutorial · 3:00' if include_video else 'Read walkthrough')
            .replace('@@ARTICLES@@', '\n'.join(articles)))
    output.write_text(page, encoding='utf-8', newline='\n')


if __name__ == '__main__':
    build_guide(ROOT / 'START-HERE.html')
