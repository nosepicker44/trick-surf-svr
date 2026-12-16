"""Qt integration test with local API fixtures, source-tick scrubbing and a captured render request."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import time
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog
from tricksurf import ROOT, core, scene
from tricksurf.core import Library
from tricksurf.storage import file_stamp
from tricksurf.ui import pages
from tricksurf.ui.app import Editor, STYLE
from tricksurf.ui.widgets import Browser
from test_download_replays import SampleApi


class Api(SampleApi):
    def json(self, path):
        if path == '/games/1/maps/9/tricks':
            return [{'name':'!fish', 'id':17, 'tier':7}]
        return super().json(path)


def wait(condition):
    start = time.monotonic()
    while not condition():
        app.processEvents()
        time.sleep(.005)
        if time.monotonic() - start > 30:
            raise TimeoutError('UI operation timed out')


app = QApplication([])
app.setStyle('Fusion')
app.setStyleSheet(STYLE)

scratch = TemporaryDirectory()
pages.SETTINGS = Path(scratch.name)/'test.json'
with patch.object(scene, 'find_game', side_effect=ValueError('No game installed')):
    editor = Editor()
    editor.show()
    wait(lambda: not editor.loading)
    assert editor.status.text() == '' and editor.scene_label.text() == 'Route only'
    assert 'de_dust2.bsp' in editor.scene_label.toolTip()
assert editor.pages.currentWidget() is editor.setup_page and not editor.pending_live and not editor.job
editor.choose_start(False)
assert editor.pages.currentWidget() is editor.home
assert not editor.home.findChild(pages.Banner).image.isNull()
guide = Path(scratch.name)/'Zoë #1 雪'/'START-HERE.html'
guide.parent.mkdir()
with patch.object(core, 'ROOT', guide.parent), \
        patch.object(core, 'DOWNLOADS', guide.parent/'downloads'), \
        patch.object(core.downloads, 'urlopen') as http, \
        patch.object(pages.QDesktopServices, 'openUrl', return_value=True) as opened:
    editor.help_button.click()
    assert not opened.called and str(guide) in editor.status.text()
    guide.write_text('<p>Local help</p>', encoding='utf-8')
    for index, section in enumerate(('start', 'editing', 'downloads', 'defaults', 'rendering')):
        editor.nav[index].click()
        editor.help_button.click()
        url = opened.call_args.args[0]
        assert url.isLocalFile() and Path(url.toLocalFile()) == guide and url.fragment() == section
        assert editor.pages.currentIndex() == index and not editor.job
    editor.nav[1].click()
    editor.inspector.setCurrentIndex(1)
    editor.play()
    wait(lambda: editor.isActiveWindow())
    opened.reset_mock()
    QTest.keyClick(editor.fields['title'], Qt.Key.Key_F1)
    wait(lambda: opened.called)
    assert opened.call_args.args[0].fragment() == 'customization' and editor.timer.isActive()
    editor.pause()
    editor.inspector.setCurrentIndex(0)
    opened.return_value = False
    editor.help_button.click()
    assert str(guide) in editor.status.text() and not http.called
with patch.object(editor,'begin_job') as start, patch.object(core.downloads,'urlopen') as http:
    editor.choose_start(True, connect=False)
    editor.load(ROOT/'examples/custom.txt')
    wait(lambda: start.called and not editor.loading)
    assert start.call_args.args[1] is None
    assert start.call_args.args[0][0].map == editor.clip.map
    for tick in (32,55,76,54,33):
        editor.seek(tick)
    assert not http.called and start.call_count == 1
editor.demo = True
editor.nav[3].click()
assert editor.defaults.fields["auto_live"].isChecked()
editor.defaults.fields["auto_live"].setChecked(False)
editor.defaults.fields['loop'].setChecked(False)
editor.defaults.fields['speed'].setValue(.75)
editor.defaults.save()
assert not editor.loop.isChecked()
editor.nav[4].click()
editor.svr.fields['fps'].setCurrentText('60')
editor.svr.save()
saved, _ = pages.read_preferences()
assert (saved['speed'], saved['fps'], saved['loop']) == (.75, 60, False)
with patch.object(core,'DOWNLOADS',Path(scratch.name)/'downloads'):
    library = core.Library(Api())
    batch = library.resolve('https://trick.surf/maps/tsurf_concretejungle/tricks/fish')
    clips, errors = library.download(*batch, lambda _:None, core.DOWNLOADS)
    assert not errors
    editor.nav[2].click()
    table = editor.downloads.table
    wait(lambda: editor.downloads.indexing is None)
    assert table.rowCount() == 2
    editor.downloads.search.setText('no such map')
    assert table.isRowHidden(0)
    editor.downloads.search.setText('concretejungle')
    assert not table.isRowHidden(0)
    table.selectRow(0)
    editor.downloads.insert.click()
    assert editor.pages.currentWidget() is editor.workspace
    assert editor.rec.info['speed'] == .75
    editor.dirty = False
    wait(lambda: not editor.loading)
editor.load(ROOT / 'examples/custom.txt')
editor.queue.setCurrentRow(1)
wait(lambda: not editor.loading)
assert editor.rec.duration_ms == 1000
assert editor.clip.options['player'] == 'Zoë'
proof = Path(scratch.name)/'proof.mp4'
proof.write_bytes(b'preview')
editor.proof = (editor.signature(), proof, file_stamp(proof))
assert editor.proof_current()
proof.write_bytes(b'replaced preview')
assert not editor.proof_current()
timeline = editor.timeline
for tick, key in [(24, Qt.Key.Key_I), (56, Qt.Key.Key_O)]:
    x = timeline.x(tick)
    QTest.mouseClick(timeline, Qt.MouseButton.LeftButton, pos=QPoint(x, 20))
    assert editor.tick == tick
    QTest.keyClick(editor.view, key)
assert (editor.rec.start, editor.rec.end) == (24, 56)
QTest.keyClick(editor.view, Qt.Key.Key_Left)
assert editor.tick == 55
editor.duplicate()
editor.option('speed', '0.25')
editor.themes['mono'].click()
assert editor.clips[1].options['speed'] == '0.5'
editor.seek(24)
editor.play()
wait(lambda: editor.tick > 24)
editor.pause()
assert editor.view.pose
with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(ROOT/'ui-test-only.mp4'), '')), \
        patch.object(editor, 'confirm_engine', return_value=True), \
        patch.object(editor, 'start_render') as job:
    editor.render_clip.click()
    assert len(job.call_args.args[0]) == 1
    assert job.call_args.args[0][0].options['hud_theme'] == 'mono'
    editor.render_all.click()
    assert len(job.call_args.args[0]) == 6
browser = Browser(editor, Library(Api()))
browser.show()
wait(lambda: not browser.busy)
browser.choose(browser.tricks.item(0))
wait(lambda: not browser.busy)
assert browser.table.rowCount() == 2
browser.table.selectAll()
assert len(browser.selected()) == 2
browser.close()
editor.dirty = False
wait(lambda: not editor.loading and not editor.setup_page.busy)
editor.close()
print('Desktop UI passed')
