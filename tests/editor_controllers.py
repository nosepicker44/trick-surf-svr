"""Check independent editor windows and controller handoffs without launching CS:S."""

import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication, QWidget

from stock_fixtures import write_stock_fixtures
from tricksurf import engine, scene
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
    finally:
        for window in windows:
            window.workspace.dirty = False
            window.close()
        wait(lambda: all(not window.isVisible() for window in windows))

print('Independent editor controllers, live handoff and batch ownership passed')
