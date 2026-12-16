"""Per-window textured preview and explicit, local map asset preparation."""
from collections import OrderedDict
from threading import Event

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHeaderView, QMessageBox, QProgressBar, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

from tricksurf import assets, core, scene
from tricksurf.ui.widgets import Worker, button, label, resize_for_screen, row


class OfflinePreview:
    """Keep the latest selection, one GL context and a bounded CPU cache."""

    def __init__(self, window):
        self.window = window
        self.renderer = self.active = self.pending = self.error = None
        self.cache = OrderedDict()
        self.timer = QTimer(window)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.start)

    def stop(self):
        self.timer.stop()
        self.active = None
        if self.pending:
            self.pending.set()

    def shutdown(self):
        self.stop()
        self.cache.clear()
        if self.renderer:
            self.renderer.release()
            self.renderer = None

    def describe(self, text, detail=''):
        w = self.window
        w.playlist.draft_label = text
        if not w.session.job and not w.session.decoder:
            w.scene_label.setText(text)
            w.scene_label.setToolTip(detail or text)
        w.view.update()

    def select(self):
        self.stop()
        w = self.window
        if w.closing:
            return
        if w.view.overhead:
            self.describe('Overhead route')
        elif not w.view.scene:
            self.describe('Route only', f'Install {w.playlist.scene_key}.bsp or prepare its offline assets for 3D.')
        elif w.map_mode.currentText() == 'Sketch':
            self.describe('Map sketch')
        elif w.playlist.scene_key not in assets.STEMS:
            self.describe('Map sketch', 'Textured mode is available for catalogued maps.')
        elif self.error or QGuiApplication.platformName() in ('offscreen', 'minimal'):
            self.describe('Map sketch', self.error or 'Desktop OpenGL unavailable on this Qt platform.')
        else:
            self.describe('Loading textures…', 'Showing the sketch while preparing the map.')
            self.timer.start(110)

    def start(self):
        w = self.window
        if w.closing or self.pending or not w.view.scene or w.map_mode.currentText() != 'Textured':
            return
        stem = w.playlist.scene_key
        try:
            if self.renderer is None:
                from tricksurf.ui.gl_scene import Renderer
                self.renderer = Renderer()
            info = assets.status(stem)
        except Exception as exc:
            self.error = str(exc)
            self.describe('Map sketch', self.error)
            return
        key = stem, info['asset_id'] if info else None
        if key in self.cache:
            self.cache.move_to_end(key)
            self.install(self.cache[key])
            return
        cancel = self.pending = Event()

        def prepare(_):
            from tricksurf.surfaces import load_world
            try:
                return load_world(stem, cancelled=cancel.is_set)
            except InterruptedError:
                if not cancel.is_set():
                    raise
                return None

        def complete(world=None, error=''):
            self.pending = None
            if w.closing:
                return
            if cancel.is_set() or w.playlist.scene_key != stem:
                # The latest selection may have fired its timer during this load.
                if not self.timer.isActive() and not self.active:
                    self.start()
                return
            if error:
                self.describe('Map sketch', error)
                return
            self.cache[key] = world
            while len(self.cache) > 1 and (len(self.cache) > 3 or sum(m.size for m in self.cache.values()) > 512 << 20):
                self.cache.popitem(last=False)
            self.install(world)

        Worker(w, prepare, complete, w.message, lambda error: complete(error=error)).start()

    def install(self, world):
        if not any(mat and mat.base for mat in world.materials.values()):
            self.describe('Map sketch', 'No map textures found. Choose Setup & logs → Offline assets…')
            return
        try:
            if world is not self.renderer.world:
                self.renderer.install(world)
        except Exception as exc:
            self.describe('Map sketch', str(exc))
            return
        self.active = world
        missing = (len(world.missing) + world.mesh.stats.get('missing_props', 0)
                   + world.mesh.stats.get('missing_dynamic_props', 0))
        caption = f'{missing} missing' if missing else 'Offline 3D'
        detail = self.renderer.device
        if missing:
            detail += '\nPrepare offline assets from Setup & logs.\n' + '\n'.join(world.missing[:8])
        self.describe(caption, detail)

    def frame(self, pose, fov, width, height):
        if self.active:
            try:
                return self.renderer.draw(pose, fov, width, height)
            except Exception as exc:
                self.active = None
                self.describe('Map sketch', str(exc))
        return None


class OfflineAssets(QDialog):
    """Prepare or verify all maps without blocking the editor's event loop."""

    def __init__(self, window):
        super().__init__(window)
        self.editor = window
        self.stop = Event()
        self.busy = False
        self.stems = list(assets.STEMS)
        self.setWindowTitle('Offline assets  ·  TrickSurf')
        resize_for_screen(self, 760, 628)
        box = QVBoxLayout(self)
        box.addWidget(label('Offline assets', 'heading'))
        note = label(
            'The app includes all 15 maps ready for offline preview. Verify checks the files '
            'without connecting to Steam. To restore a missing cache, extract the release again or prepare '
            'the maps from installed CS:S files. Preparation downloads BSPSource if needed.', 'caption')
        note.setWordWrap(True)
        box.addWidget(note)
        self.table = QTableWidget(len(self.stems), 4)
        self.table.setHorizontalHeaderLabels(['Map', 'Cache', 'Size', 'Details'])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(25)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        box.addWidget(self.table, 1)
        self.progress = QProgressBar()
        self.progress.setRange(0, len(self.stems))
        self.progress.setVisible(False)
        box.addWidget(self.progress)
        self.info = label('', 'muted')
        self.info.setWordWrap(True)
        box.addWidget(self.info)
        self.actions = [
            button(title, lambda checked, k=key: self.run(k), key == 'verify')
            for key, title in [('prepare', 'Prepare all maps'), ('verify', 'Verify'),
                               ('rebuild', 'Rebuild'), ('clear', 'Clear cache')]
        ]
        self.close_btn = button('Close', self.reject)
        box.addLayout(row(*self.actions, None, self.close_btn))
        self.refresh()

    def refresh(self, issues=None, verified=False):
        total = ready = 0
        for i, stem in enumerate(self.stems):
            issue = (issues or {}).get(stem)
            try:
                info = assets.status(stem)
            except (OSError, ValueError) as exc:
                issue, info = str(exc), None
            state, size, detail = 'Not cached', '—', 'Preview uses available local files'
            if info:
                total += info['bytes']
                ready += 1
                size = f"{info['bytes']/2**20:.1f} MiB"
                state = 'Verified' if verified else 'Cached'
                detail = f"{info['files']:,} files · {info['extractor']}"
                if info['missing']:
                    state = 'Partial'
                    detail = f"{len(info['missing'])} unresolved · " + ', '.join(info['missing'][:5])
                elif info.get('optional_missing'):
                    detail += f" · {len(info['optional_missing'])} optional unavailable"
            if issue:
                state, detail = 'Check failed', issue
            for j, value in enumerate((stem, state, size, detail)):
                item = QTableWidgetItem(value)
                if j == 3 and info and info.get('optional_missing'):
                    item.setToolTip(value + '\n' + '\n'.join(info['optional_missing'][:8]))
                else:
                    item.setToolTip(value)
                self.table.setItem(i, j, item)
        self.info.setText(f'{ready} of {len(self.stems)} cached  ·  {total/2**30:.2f} GiB  ·  {assets.CACHE}')

    def reject(self):
        if self.busy:
            self.stop.set()
            self.close_btn.setEnabled(False)
            self.info.setText('Stopping after the current operation…')
        else:
            super().reject()

    def run(self, action):
        if self.busy:
            return
        if action == 'clear' and QMessageBox.question(
            self, 'Clear offline cache?', 'Delete the bundled preview assets? To restore them, extract the release '
            'again or prepare the maps from CS:S. Your replays and installed game files stay in place.'
        ) != QMessageBox.Yes:
            return
        self.busy = True
        self.stop.clear()
        self.close_btn.setText('Cancel')
        self.progress.setValue(0)
        self.progress.show()
        for b in self.actions:
            b.setEnabled(False)

        def work(report):
            issues = {}
            for i, stem in enumerate(self.stems):
                if self.stop.is_set():
                    break
                report(str(i))
                try:
                    if action == 'clear':
                        assets.clear(stem)
                    elif action == 'verify':
                        assets.verify(stem)
                    else:
                        assets.prepare(stem, rebuild=action == 'rebuild', cancelled=self.stop.is_set)
                except assets.BSPSourceError as exc:
                    issues[stem] = str(exc)
                    break
                except Exception as exc:
                    if self.stop.is_set():
                        break
                    issues[stem] = str(exc)
            return issues

        def progress(index):
            self.progress.setValue(int(index))
            self.info.setText(f'{action.title()}  ·  {self.stems[int(index)]}')

        def done(issues):
            self.busy = False
            self.close_btn.setEnabled(True)
            self.close_btn.setText('Close')
            self.progress.hide()
            for b in self.actions:
                b.setEnabled(True)
            self.refresh(issues, action == 'verify' and not self.stop.is_set())
            if self.stop.is_set():
                self.info.setText('Stopped.  ' + self.info.text())
            elif issues:
                self.info.setText(next(iter(issues.values())))
            if action != 'verify' and not self.editor.closing:
                scene.load_scene.cache_clear()
                self.editor.offline.cache.clear()
                self.editor.playlist.load_map(self.editor.playlist.scene_key)

        Worker(self, work, done, progress, lambda error: done(dict.fromkeys(self.stems, error))).start()
