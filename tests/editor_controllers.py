"""Check independent editor windows and controller handoffs without launching CS:S."""

import os
from functools import partial
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

from stock_fixtures import write_stock_fixtures
from tricksurf import engine, jobs, scene
from tricksurf.storage import file_stamp
from tricksurf.themes import THEMES
from tricksurf.ui import pages
from tricksurf.ui.app import Editor, STYLE
from tricksurf.ui.playlist import PlaylistController
from tricksurf.ui.production import ProductionController
from tricksurf.ui.session import SessionController
from tricksurf.ui.workspace import WorkspaceController


def wait(condition):
    deadline = time.monotonic() + 15
    while not condition():
        app.processEvents()
        if time.monotonic() > deadline:
            raise TimeoutError('Controller transition timed out')
        time.sleep(0.003)


def check_windows(first, second):
    for name, owner in (
        ('workspace', WorkspaceController),
        ('playlist', PlaylistController),
        ('session', SessionController),
        ('production', ProductionController),
    ):
        controller = getattr(first, name)
        assert isinstance(controller, owner) and controller is not getattr(second, name)
    assert first.production.journal is not second.production.journal
    assert first.playlist.timer is not second.playlist.timer
    assert first.playlist.clip is not second.playlist.clip
    assert first.workspace.recents is not second.workspace.recents
    assert first.workspace.global_options is not second.workspace.global_options

    workspace = first.workspace
    profile = first.view.profile
    assert profile is workspace.profile and profile is not second.view.profile
    defaults = workspace.global_options.copy()
    workspace.settings_changed({'theme': 'classic'})
    assert workspace.profile is profile and profile['hud_theme'] == 'classic'
    assert workspace.dirty and workspace.global_options == defaults
    assert first.render_all.palette().button().color().name() == THEMES['classic']
    assert second.render_all.palette().button().color().name() == THEMES['glacier']
    assert first.timeline.palette().windowText().color().name() == THEMES['classic']
    assert first.theme_picker.currentData() == 'glacier'  # explicit cut override
    assert first.queue.model().values(3)[7] == 'Classic'  # inherited movie theme
    assert second.workspace.options['theme'] == 'glacier' and not second.workspace.undo_stack
    workspace.undo()
    assert first.view.profile is workspace.profile is profile
    assert profile['hud_theme'] == 'glacier' and not workspace.dirty
    assert first.render_all.palette().button().color().name() == THEMES['glacier']
    workspace.redo()
    assert profile['hud_theme'] == 'classic' and workspace.dirty
    workspace.undo()

    first.queue.setCurrentRow(1)
    first.option('hud_theme', 'mono')
    assert first.playlist.index == 1 and first.playlist.rec.info['hud_theme'] == 'mono'
    assert second.playlist.index == 0 and second.playlist.tick == 50
    assert second.playlist.clips[1].options['hud_theme'] == 'ember'
    assert not second.workspace.dirty
    assert first.render_all.palette().button().color().name() == THEMES['glacier']
    first.option('hud_theme', 'auto')
    wait(lambda: first.queue.model().values(1)[7] == 'Glacier')
    assert first.playlist.clip.options['hud_theme'] == 'auto'
    assert first.theme_picker.currentData() == 'glacier'
    workspace.undo()
    workspace.undo()


def check_handoff(first, second, folder, attempts):
    session = first.session
    clip = first.playlist.clip
    proof = folder / 'preview.mp4'
    proof.write_bytes(b'preview')
    session.proof = (session.signature(), proof, file_stamp(proof))
    session.choose_start(True, connect=False)
    assert session.live_wanted and not second.session.live_wanted
    session.begin_job([clip], None)
    # The fake worker finishes on the next event loop turn. Request review and
    # then a movie before the live shutdown callback gets to choose a successor.
    first.final_btn.click()
    assert session.review_pending and session.job.cancel.is_set()
    movie = folder / 'queued.mp4'
    session.queue_job([clip], movie)
    assert session.next_job and not session.review_pending
    assert not second.session.job and not second.session.next_job and not second.session.proof
    wait(lambda: session.job is None)
    assert attempts == [None, movie] and session.next_job is None
    session.choose_start(False, connect=False)
    assert session.manual_offline and not second.session.manual_offline


def check_batch(first, second):
    # A delayed next-row callback from the previous batch can arrive during retry.
    queue = first.production
    active = {'state': 'Checking'}
    waiting = {'state': 'Queued'}
    queue.batch_active = True
    queue.batch_row = active
    queue.batch_waiting.append(waiting)
    try:
        queue.start_next()
        assert queue.batch_active and queue.batch_row is active
        assert queue.batch_waiting == [waiting] and waiting['state'] == 'Queued'
        assert not second.production.batch_waiting and not second.production.batch_active
        queue.batch_waiting.clear()
        queue.start_next()
        assert queue.batch_active and queue.batch_row is active
    finally:
        queue.batch_active = False
        queue.batch_row = None
        queue.batch_waiting.clear()


def check_preflight(window, folder):
    production = window.production
    page = window.jobs_page
    window.page(5)
    assert page.add_batch.isEnabled()
    assert not any(b.isEnabled() for b in (
        page.run_queued, page.stop_queue, page.retry_selected, page.retry_failed,
        page.cancel_queued, page.show_logs, page.open_folder, page.open_movie,
    ))
    window.page(1)
    window.queue.setCurrentRow(3)
    with patch.object(QFileDialog, 'getSaveFileName') as picker:
        window.render_clip.click()
        picker.assert_not_called()
        assert 'Clip 04' in window.status.text() and 'disabled' in window.status.text()

    window.queue.setCurrentRow(2)
    window.search.setText('Through the arch')
    assert window.queue.isRowHidden(2) and window.playlist.index == 2
    movie = folder / 'Selected cut.mp4'
    with (
        patch('tricksurf.ui.production.plan', partial(jobs.plan, game_checks=False)),
        patch.object(QFileDialog, 'getSaveFileName', return_value=(str(movie), '')),
    ):
        window.render_clip.click()
        panel = production.preflight_dialog
        wait(panel.run.isEnabled)
        assert panel.jobs[0].indices == [3]
        assert 'Clip 03' in panel.details.toPlainText() and 'de_train' in panel.details.toPlainText()
        assert 'Hidden by playlist search' in panel.description.text()
        panel.mode.setCurrentText(jobs.SEPARATE)
        panel.folder.setText(str(folder / 'stock'))
        panel.template.setText('cut-{index:02d}.mp4')
        panel.mode.setCurrentText(jobs.GROUPED)
        panel.template.setText('one-{map}.mp4')
        panel.mode.setCurrentText(jobs.SEPARATE)
        assert panel.template.text() == 'cut-{index:02d}.mp4'
        assert Path(panel.folder.text()) == folder / 'stock'
        panel.mode.setCurrentText(jobs.GROUPED)
        assert panel.template.text() == 'one-{map}.mp4'
        panel.mode.setCurrentText(jobs.JOINED)
        assert panel.template.text() == movie.name and Path(panel.folder.text()) == folder
        panel.check()
        wait(panel.queue.isEnabled)
        panel.queue.click()
        row = production.journal.rows[0]
        assert row['indices'] == [3] and 'Clip 03' in page.detail.toPlainText()
        assert page.run_queued.isEnabled() and page.cancel_queued.isEnabled()
        assert page.open_folder.isEnabled() and not page.open_movie.isEnabled()
        page.table.clearSelection()
        assert not page.cancel_queued.isEnabled() and not page.open_folder.isEnabled()
        page.table.selectRow(0)
        page.cancel_queued.click()
        assert row['state'] == 'Cancelled' and page.retry_selected.isEnabled()
        assert not page.run_queued.isEnabled() and not page.retry_failed.isEnabled()

        # A later validation error must still identify the same original cut.
        row['clips'][0]['options']['speed'] = 'invalid'
        row['state'] = 'Queued'
        production.run_rows([row])
        assert page.stop_queue.isEnabled() and not page.run_queued.isEnabled()
        wait(lambda: not production.batch_active)
        assert row['state'] == 'Failed' and 'Clip 3' in row['reason'] and 'de_train' in row['reason']
        assert row['reason'].count('train.replay') == 1
        assert page.retry_failed.isEnabled() and not page.stop_queue.isEnabled()
        row['state'] = 'Complete'
        row['logs'] = str(folder)
        movie.write_bytes(b'movie')
        (folder / 'session.json').write_text('{}')
        page.refresh()
        assert page.open_movie.isEnabled() and page.show_logs.isEnabled()
        assert not page.retry_selected.isEnabled() and not page.cancel_queued.isEnabled()

        # Playlist search only affects visibility, including for repeated files.
        production.batch_dialog()
        panel = production.preflight_dialog
        panel.folder.setText(str(folder))
        panel.mode.setCurrentText(jobs.GROUPED)
        panel.check()
        wait(panel.queue.isEnabled)
        assert [job.indices for job in panel.jobs] == [[1, 2], [3]]
        assert 'Clip 02' in panel.details.toPlainText() and 'Clip 04' not in panel.details.toPlainText()
        panel.reject()


assert Editor.__bases__ == (QWidget,)
app = QApplication([])
app.setStyle('Fusion')
app.setStyleSheet(STYLE)
attempts = []
with (
    TemporaryDirectory() as tmp,
    patch.object(pages, 'SETTINGS', Path(tmp) / 'preferences.json'),
    patch.object(scene, 'find_game', side_effect=ValueError('Offline test')),
    patch.object(engine.Engine, 'run', lambda job, report: attempts.append(job.movie)),
):
    pages.SETTINGS.write_text('{"setup_done": true, "auto_live": false}', encoding='utf-8')
    project = write_stock_fixtures(Path(tmp)) / 'timing.svrproject'
    windows = [Editor(project), Editor(project)]
    try:
        for window in windows:
            window.show()
        wait(lambda: all(not window.playlist.loading for window in windows))
        check_windows(*windows)
        check_handoff(*windows, Path(tmp), attempts)
        check_batch(*windows)
        check_preflight(windows[1], Path(tmp))
    finally:
        for window in windows:
            window.workspace.dirty = False
            window.close()
        wait(lambda: all(not window.isVisible() for window in windows))

print('Independent editor controllers, live handoff, preflight and render queue passed')
