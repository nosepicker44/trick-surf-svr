"""Additional Qt workflow checks, including a restartable fake render queue."""

import os
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QItemSelectionModel, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QInputDialog,
    QMessageBox,
    QPushButton,
)
from stock_fixtures import write_stock_fixtures
from test_download_replays import SampleApi

from tricksurf import core, engine, jobs, scene
from tricksurf.project import load_project, save_project
from tricksurf.storage import file_stamp, save_json
from tricksurf.ui import pages, production, setup
from tricksurf.ui.app import STYLE, Editor
from tricksurf.ui.creative import Curves, Designer


def wait(check, limit=15):
    start = time.monotonic()
    while not check():
        app.processEvents()
        time.sleep(0.003)
        if time.monotonic() - start > limit:
            raise TimeoutError(w.status.text())


def select(indices):
    w.queue.setCurrentRow(indices[0])
    flags = QItemSelectionModel.SelectionFlag
    for n in indices[1:]:
        w.queue.selectionModel().select(w.queue.model().index(n, 0), flags.Select | flags.Rows)
    assert w.playlist.selected_rows() == indices, (
        w.playlist.selected_rows(),
        w.playlist.index,
        [index.row() for index in w.queue.selectionModel().selectedRows()],
    )


def plan_offline(*args, **kwargs):
    return jobs.plan(*args, game_checks=False, **kwargs)


class FakeEngine:
    attempts = []

    def __init__(self, clips, settings, movie):
        self.clips = clips
        self.settings = settings
        self.movie = movie
        self.cancel = Event()
        self.live = False
        self.total = 0

    def run(self, report):
        self.attempts.append(self.movie.name)
        if self.movie.name == '02.mp4' and self.attempts.count('02.mp4') == 1:
            raise ValueError('Simulated encode failure')
        with self.movie.open('xb') as file:
            file.write(self.movie.name.encode())
        return self.movie


app = QApplication([])
app.setStyle('Fusion')
app.setStyleSheet(STYLE)
scratch = TemporaryDirectory()
folder = Path(scratch.name)
pages.SETTINGS = folder / 'preferences.json'
core.DOWNLOADS = folder / 'downloads'
engine.DIAGNOSTICS = folder / 'diagnostics'
setup.readiness = lambda *_: [('No Steam', False, 'Offline tests')]
scene.find_game = lambda: (_ for _ in ()).throw(ValueError('Offline tests'))
stock = write_stock_fixtures(folder)
startup = stock / 'timing.svrproject'
w = Editor(startup)
w.show()
wait(lambda: w.isActiveWindow() and not w.playlist.loading and not w.setup_page.busy)
assert w.pages.currentWidget() == w.setup_page and not w.session.pending_live
assert w.workspace.project == startup and w.playlist.tick == 50 and not w.session.job
w.session.choose_start(False)
assert not w.workspace.options['auto_live'] and w.pages.currentIndex() == 1 and w.playlist.tick == 50
assert w.workspace.load(stock / 'custom.txt')
w.resize(1280, 720)
wait(lambda: len(w.queue.model().records) == 5 and not w.playlist.loading)
assert w.height() == 720 and w.queue.viewport().height() >= w.queue.rowHeight(0) * 3
assert w.queue.columnWidth(2) > 100
assert w.queue.model().frames == [120, 120, 96, 120, 86]
w.expand.click()
app.processEvents()
assert w.queue.viewport().height() >= w.queue.rowHeight(0) * 12
w.expand.click()
w.queue.setCurrentRow(1)
w.view.setFocus()
app.processEvents()
assert w.playlist.index == 1 and w.playlist.rec.start == 30 and w.playlist.rec.end == 69
t = w.timeline
t.zoom_cut()
assert t.span < 50 and t.at(t.x(54)) == 54
center = QPoint(t.x(45), 48)
before = t.at(center.x())
event = QWheelEvent(
    QPointF(center),
    QPointF(t.mapToGlobal(center)),
    QPoint(),
    QPoint(0, 120),
    Qt.MouseButton.NoButton,
    Qt.KeyboardModifier.NoModifier,
    Qt.ScrollPhase.NoScrollPhase,
    False,
)
QApplication.sendEvent(t, event)
assert t.span < 36 and t.at(center.x()) == before
left = t.left
QTest.mousePress(t, Qt.MouseButton.MiddleButton, pos=center)
QTest.mouseMove(t, center + QPoint(45, 0))
QTest.mouseRelease(t, Qt.MouseButton.MiddleButton, pos=center + QPoint(45, 0))
assert t.left < left
w.playlist.seek(90)
assert t.left <= 90 <= t.left + t.span and t.span < 36
t.fit()
QTest.mouseClick(t, Qt.MouseButton.LeftButton, pos=QPoint(t.x(30), 42))
assert w.playlist.tick == 30 and not w.workspace.dirty
w.snap.setChecked(True)
assert t.at(t.x(50) + 4) == 50
w.snap.setChecked(False)
QTest.mousePress(t, Qt.MouseButton.LeftButton, pos=QPoint(t.x(30), 42))
QTest.mouseMove(t, QPoint(t.x(40), 42))
QTest.mouseRelease(t, Qt.MouseButton.LeftButton, pos=QPoint(t.x(40), 42))
assert w.playlist.rec.start == 40 and w.workspace.dirty
QTest.keyClick(w.view, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
assert w.playlist.rec.start == 30 and not w.workspace.dirty
QTest.keyClick(w.view, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
assert w.playlist.rec.start == 40
w.playlist.seek(50)
with patch.object(QInputDialog, 'getText', return_value=('Ramp 雪', True)):
    w.workspace.add_marker()
assert w.playlist.clip.markers == {50: 'Ramp 雪'}
w.preview_speed.setCurrentIndex(0)
w.playlist.play()
assert w.playlist.play_rate == 0.25 and w.playlist.clip.options['speed'] == '0.5'
w.playlist.pause()
w.fullscreen()
app.processEvents()
assert w.viewer and w.viewer.isFullScreen()
w.viewer.close()
assert w.viewer is None and w.view.isVisible()
select([1, 3])
w.playlist.copy_settings()
w.playlist.bulk_options({'hud_theme': 'mono'})
assert w.playlist.clips[1].options['hud_theme'] == w.playlist.clips[3].options['hud_theme'] == 'mono'
w.playlist.paste_settings()
assert w.playlist.clips[3].options['hud_theme'] == 'ember'
w.playlist.enable_rows(False)
assert not w.playlist.clips[1].enabled and not w.playlist.clips[3].enabled
w.playlist.move_to(0)
assert w.playlist.selected_rows() == [0, 1] and w.playlist.index == 0
w.playlist.duplicate()
assert w.playlist.selected_rows() == [2, 3] and len(w.playlist.clips) == 7
w.playlist.clips[2].markers[50] = 'other'
assert w.playlist.clips[0].markers[50] == 'Ramp 雪'
w.playlist.remove()
assert len(w.playlist.clips) == 5 and w.playlist.clips[0].markers[50] == 'Ramp 雪'
w.search.setText('train')
assert w.queue.isRowHidden(0) and not w.queue.isRowHidden(3)
assert not w.playlist.selected_rows() and not w.bulk.isEnabled()
w.playlist.enable_rows(True)
assert not w.playlist.clips[0].enabled
w.search.clear()
w.queue.setCurrentRow(0)
w.option('end', '9999')
assert not w.playlist.rec.valid
w.playlist.seek(46)
w.workspace.autosave()
recovery = w.workspace.recovery_file
assert recovery.is_file()
assert load_project(recovery)[0][0].options['end'] == '9999'
# The recovery file uses paths relative to its own folder.
recovered = recovery.with_name('interrupted.svrproject')
recovered.write_bytes(recovery.read_bytes())
path = folder / 'session.svrproject'
assert w.workspace.save_to(path) and not w.workspace.dirty and not recovery.exists()
assert w.workspace.load(recovered, recovery=True) and w.workspace.dirty and w.workspace.project is None and w.session.manual_offline
assert w.playlist.tick == 46 and w.playlist.clip.markers == {50: 'Ramp 雪'} and not w.playlist.clip.enabled
w.option('end', '69')
assert w.playlist.rec.valid and w.workspace.save_to(path)
assert not recovered.exists() and list(recovered.parent.glob('interrupted.svrproject.*.saved'))
assert w.workspace.load(path) and w.playlist.tick == 46
with (
    patch.object(
        QFileDialog, 'getOpenFileNames', return_value=([str(stock / 'train.replay')], '')
    ),
    patch.object(QInputDialog, 'getItem', return_value=('', False)) as question,
):
    w.workspace.add_file()
    assert question.called and len(w.playlist.clips) == 5
with (
    patch.object(
        QFileDialog, 'getOpenFileNames', return_value=([str(stock / 'train.replay')] * 2, '')
    ),
    patch.object(QInputDialog, 'getItem', return_value=('de_train', True)) as question,
):
    w.workspace.add_file()
    assert question.call_count == 1 and [c.map for c in w.playlist.clips[-2:]] == ['de_train', 'de_train']
w.workspace.undo()
w.queue.setCurrentRow(0)
w.playlist.enable_rows(True)
w.playlist.seek(47)
# Opening the designer must not pin inherited movie or file choices.
select([4])
before = w.workspace.snapshot()
d = Designer(w)
d.apply_selection()
assert w.workspace.snapshot() == before
d.theme.buttons['ember'].click()
d.visible[0].setChecked(False)
d.opacity.setValue(29)
next(b for b in d.findChildren(QPushButton) if b.text() == 'Reset layout').click()
assert d.opacity.value() == 100 and not d.visible[0].isChecked() and d.theme.currentData() == 'ember'
d.apply_selection()
assert w.playlist.clip.options == {'hud_theme': 'ember', 'title_enabled': '0'}
d.close()
w.workspace.undo()
assert w.workspace.snapshot() == before
select([0])
d = Designer(w)
d.resize(880, 450)
d.show()
app.processEvents()
assert d.height() <= 450 and d.scroll.verticalScrollBar().maximum() > 0
assert d.scroll.horizontalScrollBar().maximum() == 0
apply_button = next(b for b in d.findChildren(QPushButton) if b.text().startswith('Apply to'))
assert d.rect().contains(apply_button.geometry()) and not d.scroll.isAncestorOf(apply_button)
d.scroll.verticalScrollBar().setValue(d.scroll.verticalScrollBar().maximum())
app.processEvents()
assert not d.opacity.visibleRegion().isEmpty()
d.theme.buttons['ember'].click()
d.canvas.repaint()
short_credit = d.canvas.boxes[0].height()
d.theme.buttons['glacier'].click()
d.canvas.repaint()
assert d.canvas.boxes[0].height() > short_credit
d.fields[9].setValue(145)
d.opacity.setValue(74)
d.set_color(2, 0x35FAFA)
d.compare.setChecked(True)
app.processEvents()
d.compare.setChecked(False)
with patch.object(QInputDialog, 'getText', return_value=('Tournament', True)):
    d.save_preset()
d.opacity.setValue(10)
d.restore_preset(1)
assert d.opacity.value() == 74
apply_button.click()
assert d.result() and not d.isVisible()
assert set(d.presets['Tournament']) == {
    'hud_theme', 'hud_layout', 'accent', 'title_enabled', 'velo_enabled', 'input_enabled'
}
assert d.presets['Tournament'].items() <= w.playlist.clip.options.items()
assert w.playlist.rec.info['layout'][12] == 74 and w.playlist.rec.info['layout'][8] == 0x35FAFA
d.close()
# Changing opacity on a mixed selection preserves individual colors and inheritance.
select([0, 4])
before = w.workspace.snapshot()
d = Designer(w)
d.opacity.setValue(63)
d.apply_selection()
assert w.playlist.rec.info['layout'][8] == 0x35FAFA
assert w.playlist.rec.info['layout'][12] == 63
assert set(w.playlist.clips[4].options) == {'hud_layout'}
assert core.Recording(w.playlist.clips[4]).info['layout'] == engine.BASE_LAYOUT[:12] + [63, 100, 0]
d.close()
w.workspace.undo()
assert w.workspace.snapshot() == before
select([0, 3])
titles = [c.options.get('title') for c in w.playlist.clips]
w.playlist.preset_list()
(preset,) = w.preset_menu.actions()
assert preset.text() == 'Tournament'
preset.trigger()
assert [c.options.get('title') for c in w.playlist.clips] == titles
assert w.playlist.clips[0].options['hud_layout'] == w.playlist.clips[3].options['hud_layout']
select([0])
keys = Curves(w)
keys.tick.setValue(50)
keys.value.setValue(72)
keys.insert()
keys.track.setCurrentIndex(2)
keys.value.setValue(300)
keys.insert()
w.playlist.bulk_options(keys.overrides())
assert w.playlist.rec.fov_at(50) == 72 and w.playlist.rec.info['freeze'] == [[50, 300]]
keys.close()
w.session.live_wanted = True
w.workspace.options['auto_live'] = True
w.session.job = SimpleNamespace(live=True, cancel=Event(), clips=[w.playlist.clip])
w.session.user_stop()
assert w.session.job.cancel.is_set()
w.session.job = None
w.queue.setCurrentRow(1)
assert w.session.manual_offline and not w.session.pending_live
w.workspace.options['auto_live'] = False
w.queue.setCurrentRow(0)
proof = folder / 'review.mp4'
proof.write_bytes(b'proof')
w.session.proof = (w.session.signature(), proof, file_stamp(proof))
w.workspace.settings_changed(dict(folder=str(folder), auto_review=False, loop=False))
assert w.session.proof_current()
assert w.svr.fields['hdr_percent'].value() == 0
w.svr.fields['hdr_percent'].setValue(50)
w.svr.save()
assert w.workspace.options['hdr_percent'] == 50 and not w.session.proof_current()
w.workspace.undo()
assert w.svr.fields['hdr_percent'].value() == 0 and w.session.proof_current()
w.workspace.settings_changed(dict(crf=18))
assert not w.session.proof_current()
w.workspace.save_to(path)
w.workspace.load(stock / 'custom.txt')
w.loop.setChecked(False)
w.playlist.enable_rows(False, [1])
w.playlist.play_all()
assert w.playlist.index == 0 and w.playlist.timer.isActive()
w.playlist.started -= 5
w.playlist.advance()
assert w.playlist.index == 2 and w.playlist.playlist_playing
for _ in range(3):
    w.playlist.started -= 5
    w.playlist.advance()
assert not w.playlist.playlist_playing and not w.playlist.timer.isActive() and w.playlist.tick == w.playlist.rec.end
w.playlist.enable_rows(True, [1])
# A bad batch can be inspected without starting a game. A valid one is persisted.
with (
    patch.object(production, 'plan', plan_offline),
    patch('tricksurf.ui.session.Engine', FakeEngine),
    patch('tricksurf.ui.widgets.traceback.print_exc'),
    patch.object(w.session, 'confirm_engine', return_value=True),
):
    w.production.preflight(w.playlist.clips, folder / 'new.mp4')
    panel = w.production.preflight_dialog
    panel.mode.setCurrentText(jobs.SEPARATE)
    panel.template.setText('same.mp4')
    panel.check()
    wait(lambda: 'Duplicate output' in panel.details.toPlainText())
    assert not panel.run.isEnabled()
    panel.template.setText('{index:02d}.mp4')
    panel.check()
    wait(lambda: panel.run.isEnabled())
    panel.submit(True)
    wait(lambda: not w.production.batch_active and not w.session.job)
    assert [r['state'] for r in w.production.journal.rows] == ['Complete', 'Failed', 'Complete', 'Complete', 'Complete']
    restored = jobs.Journal(w.production.journal.path)
    assert restored.rows[1]['reason'] == 'Simulated encode failure'
    w.jobs_page.retry_all()
    wait(lambda: not w.production.batch_active and not w.session.job)
    assert FakeEngine.attempts == ['01.mp4', '02.mp4', '03.mp4', '04.mp4', '05.mp4', '02.mp4']
    assert all(r['state'] == 'Complete' for r in w.production.journal.rows)
    assert all(Path(r['movie']).read_bytes() == Path(r['movie']).name.encode() for r in w.production.journal.rows)

    # Stop a preflight in flight, then retry the same row before it has unwound.
    pending, _ = plan_offline(w.playlist.clips, w.workspace.options, jobs.JOINED, folder, 'resume.mp4', w.playlist.inspections)
    saved = w.production.journal.append(pending)
    started, release = Event(), Event()

    def slow_check(*args, **kwargs):
        started.set()
        release.wait(5)
        return plan_offline(*args, **kwargs)

    with patch.object(production, 'plan', slow_check):
        w.production.run_rows(saved)
        wait(started.is_set)
        w.production.stop_batch()
        assert saved[0]['state'] == 'Cancelled' and w.production.batch_row is None
    w.production.retry_rows(saved)
    release.set()
    wait(lambda: not w.production.batch_active and not w.session.job)
    assert saved[0]['state'] == 'Complete' and FakeEngine.attempts.count('resume.mp4') == 1

# The queue opens its corresponding session even if a newer job exists.
for index, state in enumerate(['Failed', 'Complete']):
    session = engine.DIAGNOSTICS / str(index)
    save_json(
        session / 'session.json',
        dict(
            version=engine.VERSION,
            utc='20261216-101000-345678',
            resolution='1080p',
            output='example.mp4',
            profile={'video_fps': 120},
            status=state,
            reason=state,
        ),
    )
    (session / 'process.log').write_text(f'boot-{index}')
w.production.journal.rows[0]['logs'] = str(engine.DIAGNOSTICS / '0')
w.jobs_page.table.selectRow(0)
w.jobs_page.diagnostics()
assert w.pages.currentWidget() is w.setup_page
assert 'boot-0' in w.setup_page.detail.toPlainText()
assert 'video_fps=120' in w.setup_page.detail.toPlainText()
w.setup_page.sessions.setCurrentIndex(0)
assert 'boot-1' in w.setup_page.detail.toPlainText()

# Relinking applies to every occurrence. A sidecar update has its own backup.
missing = folder / 'old' / 'take.replay'
real = folder / 'take.replay'
real.write_bytes((stock / 'dust compressed.replay').read_bytes())
ini = folder / 'take.replay.ini'
original = b'# keep\r\nspeed=0.5\r\nstart=10\r\nend=63\r\nfov=85\r\n'
ini.write_bytes(original)
testfile = folder / 'missing.svrproject'
cuts = [
    core.Clip('de_dust2', missing, dict(hud_theme='ember')),
    core.Clip('de_dust2', missing, dict(end='52'), markers={42: 'Turn'}),
]
save_project(testfile, cuts, [], w.workspace.options, 0, 17)
assert w.workspace.load(testfile) and not w.playlist.rec


def relink_dialog():
    dialog = app.activeModalWidget()
    controls = {b.text(): b for b in dialog.findChildren(QPushButton)}
    controls['Match folder…'].click()
    controls['Apply links'].click()


with patch.object(QFileDialog, 'getExistingDirectory', return_value=str(folder)):
    QTimer.singleShot(0, relink_dialog)
    w.workspace.relink()
assert all(c.file == real for c in w.playlist.clips) and w.playlist.rec.valid
w.workspace.undo()
assert all(c.file == missing for c in w.playlist.clips)
w.workspace.redo()
assert all(c.file == real for c in w.playlist.clips) and w.playlist.clips[1].markers == {42: 'Turn'}
overrides = folder / 'overrides.ini'
with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(overrides), '')):
    w.workspace.save_ini()
assert overrides.read_text() == 'hud_theme=ember\n' and ini.read_bytes() == original
with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes) as question:
    w.workspace.update_defaults()
    assert 'here: 2' in question.call_args.args[2]
(backup,) = folder.glob('take.replay.ini.*.bak')
assert backup.read_bytes() == original and ini.read_bytes().startswith(original)
select([1])
assert (w.playlist.rec.end, w.playlist.rec.info['fov'], w.playlist.rec.info['speed'], w.playlist.rec.info['hud_theme']) == (52, 85, 0.5, 'ember')
with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(overrides), '')):
    w.workspace.load_ini()
assert w.playlist.clip.options == dict(end='52', hud_theme='ember')
assert w.workspace.save()
for example in ('first-edit.svrproject', 'double-run.svrproject'):
    assert w.workspace.load(core.ROOT / 'examples' / example)
    my_edit = folder / ('copy of ' + example)
    with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(my_edit), '')):
        assert w.workspace.save() and w.workspace.project == my_edit
    assert load_project(my_edit)[0] == w.playlist.clips

# Save must not wait for the background validator. Deliberately freeze its
# first read instead of relying on the test host to meet a timing threshold.
sample = core.read_playlist(stock / 'playlist.txt')[0][0]
many = folder / 'large.svrproject'
save_project(many, [sample] * 1200, [], w.workspace.options, 0, 10)
assert w.workspace.load(many)
entered, resume = Event(), Event()
inspect = w.playlist.inspections.inspect


def slow_inspection(clip):
    entered.set()
    assert resume.wait(10)
    return inspect(clip)


with patch.object(w.playlist.inspections, 'inspect', slow_inspection):
    wait(entered.is_set)
    try:
        assert not w.queue.model().records
        w.queue.setCurrentRow(735)
        w.option('start', '14')
        assert w.workspace.save() and not w.workspace.dirty
        stored = load_project(many)
        assert stored[3] == 735 and len(stored[0]) == 1200
        assert stored[0][735].options['start'] == '14'
        assert not stored[0][734].options
    finally:
        resume.set()
wait(lambda: len(w.queue.model().records) == 1200)
assert not any(r.problem for r in w.queue.model().records)
assert w.queue.model().records[735].info['start'] == 14

lib = core.Library(SampleApi())
batch = lib.resolve('https://trick.surf/maps/tsurf_concretejungle/tricks/fish')
lib.download(*batch, lambda _: None, core.DOWNLOADS)
w.page(2)
wait(lambda: w.downloads.indexing is None)
assert w.downloads.table.rowCount() == 2
w.downloads.favorite([1])
w.downloads.starred.setChecked(True)
assert w.downloads.table.isRowHidden(0) and not w.downloads.table.isRowHidden(1)
w.downloads.starred.setChecked(False)
w.downloads.copies.setChecked(True)
assert not w.downloads.table.isRowHidden(0) and not w.downloads.table.isRowHidden(1)
w.workspace.dirty = False
w.close()
wait(lambda: not w.isVisible())
print('Project, timeline, creative tools, offline mode, batch retry and library checks passed')
