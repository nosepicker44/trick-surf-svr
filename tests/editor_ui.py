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
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog
from tricksurf import ROOT, core, scene
from tricksurf.core import Library
from tricksurf.storage import file_stamp
from tricksurf.ui import pages
from tricksurf.ui.app import Editor, STYLE
from tricksurf.ui.widgets import Browser
from stock_fixtures import write_stock_fixtures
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
stock = write_stock_fixtures(Path(scratch.name))
pages.SETTINGS = Path(scratch.name)/'test.json'
with (
    patch('tricksurf.assets.cached_bsp', return_value=None),
    patch.object(scene, 'find_game', side_effect=ValueError('No game installed')),
    patch.object(scene.maps, 'MAPS', Path(scratch.name) / 'no-maps'),
):
    editor = Editor()
    editor.show()
    wait(lambda: not editor.playlist.loading)
    assert editor.status.text() == '' and editor.scene_label.text() == 'Route only'
    assert editor.playlist.clip.map + '.bsp' in editor.scene_label.toolTip()
assert editor.pages.currentWidget() is editor.setup_page and not editor.session.pending_live and not editor.session.job
editor.session.choose_start(False)
assert editor.pages.currentWidget() is editor.home
banner = editor.home.findChild(pages.Banner)
assert not banner.image.isNull()
with patch.object(core.downloads, 'urlopen') as requests:
    banner.tour.click()
    wait(lambda: len(editor.queue.model().records) == len(core.CATALOG))
    assert editor.pages.currentWidget() is editor.workspace_page
    assert [c.map for c in editor.playlist.clips] == [m['bsp'] for m in core.CATALOG.values()]
    assert not editor.session.job and not requests.called
    editor.queue.setCurrentRow(11)
    for width, height in ((1024, 576), (1093, 614), (1280, 720), (1536, 864)):
        editor.resize(width, height)
        app.processEvents()
        assert (editor.width(), editor.height()) == (width, height)
        assert editor.pages_button.isVisible() == (width < 1250)
        assert editor.inspector_panel.horizontalScrollBar().maximum() == 0
        assert editor.cut.sizeHint().width() <= editor.cut.width()
        assert editor.queue.viewport().height() >= editor.queue.rowHeight(0)
        assert editor.render_all.geometry().right() < editor.header_actions.width()
    editor.resize(1280, 720)
    app.processEvents()
    assert editor.view.height() >= 200
    editor.playlist_btn.click()
    app.processEvents()
    assert not editor.queue.isVisible() and editor.view.height() >= 380
    editor.playlist_btn.click()
    assert editor.queue.isVisible()
    editor.resize(940, 492)
    app.processEvents()
    assert editor.view.isVisible() and not editor.queue.isVisible()
    assert editor.timeline.geometry().bottom() < editor.play_btn.y()
    editor.playlist_btn.click()
    assert not editor.view.isVisible() and editor.queue.isVisible()
    editor.playlist_btn.click()
    assert editor.view.isVisible() and not editor.queue.isVisible()
    editor.resize(1280, 720)
    app.processEvents()
    assert editor.queue.isVisible() and editor.view.isVisible()
    assert all(field.accessibleName() for field in editor.fields.values())
    assert editor.swatch.accessibleName() and editor.defaults.fields['show_keys'].accessibleName() == 'Keys'
editor.page(0)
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
        assert editor.pages.currentIndex() == index and not editor.session.job
    editor.nav[1].click()
    editor.inspector.setCurrentIndex(1)
    editor.playlist.play()
    wait(lambda: editor.isActiveWindow())
    opened.reset_mock()
    QTest.keyClick(editor.fields['title'], Qt.Key.Key_F1)
    wait(lambda: opened.called)
    assert opened.call_args.args[0].fragment() == 'customization' and editor.playlist.timer.isActive()
    editor.playlist.pause()
    editor.inspector.setCurrentIndex(0)
    opened.return_value = False
    editor.help_button.click()
    assert str(guide) in editor.status.text() and not http.called
with patch.object(editor.session, 'begin_job') as start, patch.object(core.downloads,'urlopen') as http:
    editor.session.choose_start(True, connect=False)
    editor.workspace.load(stock / 'custom.txt')
    wait(lambda: start.called and not editor.playlist.loading)
    assert start.call_args.args[1] is None
    assert start.call_args.args[0][0].map == editor.playlist.clip.map
    for tick in (32,55,76,54,33):
        editor.playlist.seek(tick)
    assert not http.called and start.call_count == 1
editor.workspace.demo = True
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
    assert editor.downloads.empty.isVisible() and 'No matching' in editor.downloads.empty.text()
    assert not editor.downloads.toggle_favorite.isEnabled()
    editor.downloads.search.setText('concretejungle')
    assert not table.isRowHidden(0)
    table.selectRow(0)
    with patch.object(editor.downloads, 'path', Path(scratch.name)/'stars.json'):
        editor.downloads.toggle_favorite.click()
        assert editor.downloads.selection() == [0]
        editor.downloads.toggle_favorite.click()
        assert editor.downloads.selection() == [0]
    editor.downloads.insert.click()
    assert editor.pages.currentWidget() is editor.workspace_page
    assert editor.playlist.rec.info['speed'] == .75
    editor.workspace.dirty = False
    wait(lambda: not editor.playlist.loading)
editor.workspace.load(stock / 'custom.txt')
editor.queue.setCurrentRow(1)
wait(lambda: not editor.playlist.loading)
assert editor.playlist.rec.duration_ms == 1000
assert editor.playlist.clip.options['player'] == 'Zoë'
editor.snap.setFocus()
QTest.keyClick(editor.snap, Qt.Key.Key_Space)
assert editor.snap.isChecked() and not editor.playlist.timer.isActive()
editor.snap.setChecked(False)
editor.inspector.tabBar().setFocus()
tick = editor.playlist.tick
QTest.keyClick(editor.inspector.tabBar(), Qt.Key.Key_Right)
assert editor.inspector.currentIndex() == 1 and editor.playlist.tick == tick
editor.inspector.setCurrentIndex(0)
speed = editor.fields['speed']
speed.setFocus()
speed.selectAll()
QTest.keyClicks(speed, '2')
editor.workspace.last_edit -= 1  # Outside the typing coalescence interval.
QTest.keyClick(speed, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
assert speed.text() == '0.5' and editor.redo_btn.isEnabled()
QTest.keyClick(speed, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
assert speed.text() == '2'
editor.workspace.undo()
assert speed.text() == '0.5' and not editor.workspace.dirty
proof = Path(scratch.name)/'proof.mp4'
proof.write_bytes(b'preview')
editor.session.proof = (editor.session.signature(), proof, file_stamp(proof))
assert editor.session.proof_current()
with patch('tricksurf.ui.session.MovieFrames') as frames:
    frames.return_value.error = frames.return_value.image = None
    editor.map_mode.setCurrentText('Route')
    editor.session.review()
    app.processEvents()
    assert not editor.map_mode.isVisible() and editor.output_position.isVisible()
    assert editor.cut.width() >= editor.cut.sizeHint().width()
    editor.view.picture = QImage(32, 18, QImage.Format.Format_RGB32)
    editor.view.picture.fill(Qt.GlobalColor.red)
    image = editor.view.grab().toImage()
    assert image.pixelColor(image.rect().center()).name() == '#ff0000'
    editor.playlist.play_all()
    editor.playlist.pause()
    assert not editor.view.encoded and editor.view.picture is None
    assert editor.map_mode.isVisible() and editor.view.overhead
    assert editor.scene_label.text() == editor.playlist.draft_label
    assert editor.session.REVIEW_HINT not in editor.status.text()
    editor.queue.setCurrentRow(1)
    editor.map_mode.setCurrentText('Textured')
    assert editor.session.proof_current()
proof.write_bytes(b'replaced preview')
assert not editor.session.proof_current()
timeline = editor.timeline
for tick, key in [(24, Qt.Key.Key_I), (56, Qt.Key.Key_O)]:
    x = timeline.x(tick)
    QTest.mouseClick(timeline, Qt.MouseButton.LeftButton, pos=QPoint(x, 20))
    assert editor.playlist.tick == tick
    QTest.keyClick(editor.view, key)
assert (editor.playlist.rec.start, editor.playlist.rec.end) == (24, 56)
QTest.keyClick(editor.view, Qt.Key.Key_Left)
assert editor.playlist.tick == 55
editor.playlist.duplicate()
editor.option('speed', '0.25')
editor.themes['mono'].click()
assert editor.playlist.clips[1].options['speed'] == '0.5'
editor.playlist.seek(24)
editor.playlist.play()
wait(lambda: editor.playlist.tick > 24)
editor.playlist.pause()
assert editor.view.pose
with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(ROOT/'ui-test-only.mp4'), '')), \
        patch.object(editor.session, 'confirm_engine', return_value=True), \
        patch.object(editor.production, 'start_render') as job:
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
initial = browser.width()
browser.got_records((browser.name, dict(browser.trick, name='Long trick ' * 6), browser.records))
app.processEvents()
assert browser.width() == initial and browser.table.columnWidth(0) >= 120
browser.table.selectAll()
assert len(browser.selected()) == 2
browser.close()
editor.workspace.dirty = False
wait(lambda: not editor.playlist.loading and not editor.setup_page.busy)
editor.close()
wait(lambda: not editor.isVisible())
print('Desktop UI passed')
