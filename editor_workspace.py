"""Project lifetime, edit history, recovery and playlist exchange."""

import time
import uuid
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QInputDialog,
    QListWidget,
    QMenu,
    QMessageBox,
    QVBoxLayout,
)

import editor_core as core
import editor_config as config
import editor_pages as pages
from editor_engine import profile
from editor_project import (
    PROJECT_KEYS,
    file_stamp,
    load_project,
    merge_defaults,
    save_project,
)
from editor_widgets import button, label, row

REPLAY_FILTER = 'TrickSurf recordings (*.replay *.gz);;All files (*)'


def pack(c):
    return (c.map, c.file, tuple(c.options.items()), tuple(c.comments), c.enabled, tuple(c.markers.items()))


def unpack(c):
    return core.Clip(c[0], c[1], dict(c[2]), list(c[3]), c[4], dict(c[5]))


class Workspace:
    def init_workspace(self):
        self.data_dir = pages.SETTINGS.parent
        self.project = self.saved_stamp = None
        self.recovery_dir = self.data_dir / 'recovery'
        self.recovery_file = self.recovered_from = self.recovered_stamp = None
        self.undo_stack = []
        self.redo_stack = []
        self.edit_group = None
        self.global_options = self.options.copy()
        self.autosave_timer = QTimer(self)
        self.autosave_timer.setSingleShot(True)
        self.autosave_timer.timeout.connect(self.autosave)
        self.manual_offline = False
        self.file_menu = button('File', lambda: None)
        menu = QMenu(self.file_menu)
        self.file_menu.setMenu(menu)
        for name, slot, shortcut in [
            ('New from recordings…', self.new_project, 'Ctrl+N'),
            ('Open project or playlist…', self.open_playlist, 'Ctrl+O'),
            ('Save project', self.save, 'Ctrl+S'),
            ('Save project as…', self.save_as, 'Ctrl+Shift+S'),
            ('Recover draft…', self.recover, None),
            ('Relink missing recordings…', self.relink, None),
            ('Append project or playlist…', lambda: self.open_playlist(True), None),
            ('Append last download', self.recent, None),
            ('Export enabled playlist…', self.export_playlist, None),
        ]:
            menu.addAction(name + ('\t' + shortcut if shortcut else ''), slot)
            if shortcut:
                QShortcut(shortcut, self, self.save_current_page if shortcut == 'Ctrl+S' else slot)
        self.undo_btn = button('Undo', self.undo, hint='Ctrl+Z')
        self.redo_btn = button('Redo', self.redo, hint='Ctrl+Shift+Z')
        for seq, action in [
            ('Ctrl+Z', self.undo),
            ('Ctrl+Shift+Z', self.redo),
            ('Ctrl+Y', self.redo),
            ('F11', self.fullscreen),
        ]:
            shortcut = QShortcut(seq, self.workspace, action)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)

    def snapshot(self):
        return (
            tuple(pack(c) for c in self.clips),
            tuple(self.tail),
            tuple(self.options[k] for k in PROJECT_KEYS),
        )

    def reset_history(self, recovered=False):
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.edit_group = None
        self.previous = self.snapshot()
        self.clean = None if recovered else self.previous
        self.dirty = recovered
        self.new_recovery_file()

    def new_recovery_file(self):
        name = self.project.stem if self.project else 'Untitled'
        self.recovery_file = self.recovery_dir / (
            time.strftime('%Y-%m-%d %H-%M-%S ') + name[:48] + ' ' + uuid.uuid4().hex[:8] + '.svrproject'
        )
        self.update_title()

    def update_title(self):
        title = self.project.name if self.project else 'Example' if self.demo else 'Untitled'
        self.setWindowTitle(f'{"● " if self.dirty else ""}{title}  /  TrickSurf Studio')
        if self.pages.currentIndex() == 1:
            self.title.setText('Editor  •' if self.dirty else 'Editor')
            self.title.setToolTip(title + (' · Unsaved edits' if self.dirty else ''))
        self.undo_btn.setEnabled(bool(self.undo_stack))
        self.redo_btn.setEnabled(bool(self.redo_stack))

    def changed(self, group=None):
        """Coalesce typing in one field and share unchanged rows between undo states."""
        state = self.snapshot()
        if self.previous == state:
            return
        old_rows = self.previous[0]
        state = (
            tuple(
                old_rows[i] if i < len(old_rows) and old_rows[i] == r else r for i, r in enumerate(state[0])
            ),
            *state[1:],
        )
        now = time.monotonic()
        if not group or group != self.edit_group or now - self.last_edit > 0.75:
            self.undo_stack.append((self.previous, self.index, int(self.tick)))
            del self.undo_stack[:-100]
        self.last_edit, self.edit_group = now, group
        self.previous = state
        self.redo_stack.clear()
        self.demo = False
        self.mark_dirty()

    def mark_dirty(self):
        self.dirty = self.clean != self.previous
        self.update_title()
        if self.dirty:
            if not self.autosave_timer.isActive():
                self.autosave_timer.start(4000)
        else:
            self.clear_recovery()

    def restore_history(self, source, dest):
        if not source:
            return
        self.pause()
        dest.append((self.previous, self.index, int(self.tick)))
        self.previous, i, tick = source.pop()
        rows, tail, settings = self.previous
        self.clips = [unpack(c) for c in rows]
        self.tail = list(tail)
        self.restore_options(dict(zip(PROJECT_KEYS, settings)))
        self.edit_group = None
        self.rebuild(min(i, len(rows) - 1))
        self.seek(tick)
        self.mark_dirty()

    def undo(self):
        self.restore_history(self.undo_stack, self.redo_stack)

    def redo(self):
        self.restore_history(self.redo_stack, self.undo_stack)

    def restore_options(self, values):
        restart = any(values.get(k, self.options[k]) != self.options[k] for k in config.RESTART)
        self.options.update(values)
        # Session settings can change even when the map stays the same.
        if self.job and self.job.live and (self.manual_offline or restart):
            self.pending_live = self.live_wanted and not self.manual_offline
            self.stop_job()
            self.view.picture = None
        self.profile.clear()
        self.profile.update({k: str(v) for k, v in profile(self.options).items()})
        self.defaults.fill(self.options)
        self.svr.fill(self.options)
        self.mode.setText(
            '  ' + ('Headless' if self.options['headless'] else 'Windowed') + f'\n  {self.options["fps"]} fps'
        )

    def reselect(self):
        tick = self.tick
        self.select(self.index)
        self.seek(int(tick))

    def clear_recovery(self):
        self.autosave_timer.stop()
        if self.recovery_file:
            try:
                self.recovery_file.unlink(missing_ok=True)
            except OSError as exc:
                self.fail(exc)

    def autosave(self):
        if not self.dirty:
            return
        try:
            save_project(
                self.recovery_file, self.clips, self.tail, self.options, self.index, self.tick, self.project
            )
        except (ValueError, OSError) as exc:
            self.fail(f'Autosave failed. Save a project copy now. {exc}')
            self.autosave_timer.start(15000)

    def recoveries(self):
        return sorted(
            (p for p in self.recovery_dir.glob('*.svrproject') if p != self.recovery_file),
            key=lambda p: (file_stamp(p) or (0, 0))[1],
            reverse=True,
        )

    def recover(self):
        files = self.recoveries()
        if not files:
            self.message('No other recovery copies were found.')
            return
        names = []
        for p in files:
            stamp = file_stamp(p)
            when = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(stamp[1] / 1e9)) if stamp else ''
            names.append(f'{when}    ·    {p.stem[20:] if len(p.stem) > 20 else p.stem}')
        name, ok = QInputDialog.getItem(
            self, 'Recover draft', 'Last autosave. Open a copy and save it as a new project.', names, 0, False
        )
        if ok:
            self.load(files[names.index(name)], recovery=True)

    def discard(self):
        if not self.dirty:
            self.clear_recovery()
            return True
        choice = QMessageBox.StandardButton
        result = QMessageBox.question(
            self,
            'Unsaved edits',
            'Save changes to this project?',
            choice.Save | choice.Discard | choice.Cancel,
            choice.Save,
        )
        if result == choice.Save:
            return self.save()
        if result == choice.Discard:
            self.clear_recovery()
            return True
        return False

    def load(self, path, append=False, recovery=False):
        path = Path(path).absolute()
        is_project = path.suffix.lower() == '.svrproject'
        try:
            if is_project:
                clips, tail, settings, index, tick = load_project(path)
            else:
                clips, tail = core.read_playlist(path)
                settings, index, tick = {}, 0, None
        except (ValueError, OSError) as exc:
            self.fail(exc)
            return False
        if append:
            self.append_clips(clips, False)
            return True
        before = file_stamp(path)
        if not self.discard():
            return False
        if is_project and file_stamp(path) != before:
            # Save in the unsaved-changes prompt may have just updated this file.
            return self.load(path, recovery=recovery)
        self.project = path if is_project and not recovery else None
        self.saved_stamp = file_stamp(self.project) if self.project else None
        self.recovered_from = path if recovery else None
        self.recovered_stamp = file_stamp(path) if recovery else None
        self.folder = path.parent if not recovery else core.ROOT
        self.manual_offline = recovery
        self.auto_timer.stop()
        self.pending_live = False
        self.live_wanted = self.options['auto_live'] and self.setup_done and not recovery
        self.stop_review()
        self.restore_options({k: settings.get(k, self.global_options[k]) for k in PROJECT_KEYS})
        self.clips, self.tail = clips, tail
        self.demo = False
        self.reset_history(recovery)
        self.search.clear()
        self.page(1)
        self.rebuild(index)
        if tick is not None:
            self.seek(tick)
        if recovery:
            self.autosave_timer.start(4000)
            self.message('Recovered an offline draft. Save it as a new project to keep editing.')
        else:
            self.remember(path)
        self.update_title()
        return True

    def open_playlist(self, append=False):
        self.pause()
        path = QFileDialog.getOpenFileName(
            self,
            'Append' if append else 'Open project or playlist',
            str(self.folder),
            'Studio projects and SVR playlists (*.svrproject *.txt);;All files (*)',
        )[0]
        if path:
            self.load(Path(path), append)

    def save_current_page(self):
        page = self.pages.currentWidget()
        if page in (self.defaults, self.svr):
            page.save()
        else:
            self.save()

    def save(self):
        if not self.project or self.project == core.ROOT / 'examples/first-edit.svrproject':
            return self.save_as()
        if file_stamp(self.project) != self.saved_stamp:
            self.message('Project changed on disk. Choose another filename.')
            return self.save_as()
        return self.save_to(self.project)

    def save_as(self):
        self.pause()
        default = self.project or self.folder / 'Untitled.svrproject'
        if default == core.ROOT / 'examples/first-edit.svrproject':
            default = self.folder / 'My edit.svrproject'
        name = QFileDialog.getSaveFileName(
            self, 'Save project as', str(default), 'Studio project (*.svrproject)'
        )[0]
        if not name:
            return False
        path = Path(name)
        if not path.suffix:
            path = path.with_suffix('.svrproject')
            if path.exists():
                self.fail('Choose another filename. That project exists.')
                return False
        return self.save_to(path)

    def save_to(self, path):
        try:
            if path.suffix.lower() != '.svrproject':
                raise ValueError('Use the .svrproject extension.')
            if self.recovery_file and path.resolve() == self.recovery_file.resolve():
                raise ValueError('Choose a project filename separate from the automatic recovery copy.')
            save_project(path, self.clips, self.tail, self.options, self.index, self.tick)
        except (OSError, ValueError) as exc:
            self.fail(exc)
            return False
        self.project, self.folder = path, path.parent
        self.saved_stamp = file_stamp(path)
        self.clean = self.previous = self.snapshot()
        self.demo = self.dirty = False
        self.edit_group = None
        self.clear_recovery()
        source = self.recovered_from
        if (
            source
            and source.parent == self.recovery_dir
            and source != path
            and self.recovered_stamp
            and file_stamp(source) == self.recovered_stamp
        ):
            # Retain the original rescue copy, without prompting again on next launch.
            try:
                # Keep the same base directory for relative recording paths.
                source.rename(source.with_name(source.name + '.' + uuid.uuid4().hex[:6] + '.saved'))
            except OSError:
                pass
        self.recovered_from = self.recovered_stamp = None
        self.new_recovery_file()
        self.remember(path)
        self.message('Saved project  ·  ' + str(path))
        return True

    def export_playlist(self):
        name = QFileDialog.getSaveFileName(
            self, 'Export enabled cuts', str(self.folder / 'playlist-edited.txt'), 'SVR playlist (*.txt)'
        )[0]
        if not name:
            return
        try:
            path = Path(name)
            if path.suffix.lower() != '.txt':
                raise ValueError('Use a .txt filename for SVR.')
            clips = [c for c in self.clips if c.enabled]
            if not clips:
                raise ValueError('Enable at least one recording.')
            core.write_playlist(path, clips, self.tail)
            self.message(
                'Exported enabled cuts. Save a project to keep markers, disabled cuts and render settings.'
            )
        except (ValueError, OSError) as exc:
            self.fail(exc)

    def add_marker(self, tick=None):
        if not self.rec:
            return
        if tick is None or type(tick) is bool:
            tick = int(self.tick)
        previous = self.clip.markers.get(tick, '')
        name, ok = QInputDialog.getText(
            self, f'Marker at tick {tick}', 'Name the marker. Clear its name to remove it.', text=previous
        )
        if not ok:
            return
        if name.strip():
            self.clip.markers[tick] = name.strip()
        else:
            self.clip.markers.pop(tick, None)
        self.changed()
        self.timeline.set_markers(self.clip.markers)

    def marker_list(self):
        choices = [f'{t:06d}   {name}' for t, name in sorted(self.clip.markers.items())]
        if not choices:
            return self.add_marker()
        result, ok = QInputDialog.getItem(
            self, 'Go to marker', 'Source tick and marker name', choices, 0, False
        )
        if ok:
            self.seek(int(result.split()[0]))

    def fullscreen(self):
        if getattr(self, 'viewer', None):
            self.viewer.close()
            return
        dialog = self.viewer = QDialog(self)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.view)

        def restore(*_):
            self.preview_box.insertWidget(1, self.view, 5)
            self.view.show()
            self.viewer = None
            dialog.deleteLater()

        dialog.finished.connect(restore)
        QShortcut('F11', dialog, dialog.close)
        QShortcut('Space', dialog, self.play)
        QShortcut('Left', dialog, lambda: self.seek(int(self.tick) - 1))
        QShortcut('Right', dialog, lambda: self.seek(int(self.tick) + 1))
        dialog.showFullScreen()

    def ask_map(self, n):
        names = {'de_dust2', 'de_train', *(entry['bsp'] for entry in core.CATALOG.values())}
        if self.clip and self.clip.map:
            names.add(self.clip.map)
        stem, ok = QInputDialog.getItem(
            self,
            'Assign the recorded map',
            f'BSP for {n} recording(s). Leave blank to save an unresolved draft.',
            ['', *sorted(names)],
            0,
            True,
        )
        if not ok:
            return None
        try:
            return core.check_map(stem.strip()) if stem.strip() else ''
        except ValueError as exc:
            self.fail(exc)
            return None

    def new_project(self):
        self.add_file(new_project=True)

    def add_file(self, replace=False, new_project=False):
        self.pause()
        if replace:
            name = QFileDialog.getOpenFileName(self, 'Replace recording', str(self.folder), REPLAY_FILTER)[0]
            paths = [name] if name else []
        else:
            paths = QFileDialog.getOpenFileNames(self, 'Add recordings', str(self.folder), REPLAY_FILTER)[0]
        if not paths:
            return
        new = [core.Clip(core.suggested_map(Path(p)), Path(p)) for p in paths]
        unknown = [c for c in new if not c.map]
        if unknown:
            stem = self.ask_map(len(unknown))
            if stem is None:
                return
            for c in unknown:
                c.map = stem
        if new_project:
            if not self.discard():
                return
            self.project = self.recovered_from = None
            self.manual_offline = False
            self.live_wanted = self.setup_done and self.options['auto_live']
            self.restore_options({k: self.global_options[k] for k in PROJECT_KEYS})
            self.demo = True
        self.folder = Path(paths[0]).parent
        if replace:
            self.clip.file, self.clip.map = new[0].file, new[0].map
            self.changed()
            self.reselect()
        else:
            self.append_clips(new)
        if not self.clip.map:
            self.map.setFocus()
            self.message('Assign a BSP before rendering. You can save this draft now.')

    def relink(self):
        missing = list(dict.fromkeys(c.file for c in self.clips if not c.file.is_file()))
        if not missing:
            self.message('All recording files are present.')
            return
        dialog = QDialog(self)
        dialog.setWindowTitle('Relink missing recordings')
        dialog.resize(660, 380)
        box = QVBoxLayout(dialog)
        box.addWidget(label('Each replacement keeps the assigned map and all independent cuts.', 'muted'))
        items = QListWidget()
        box.addWidget(items)
        links = {}

        def refresh():
            items.clear()
            for path in missing:
                items.addItem(str(path) + ('  →  ' + str(links[path]) if path in links else ''))
            items.setCurrentRow(next((i for i, p in enumerate(missing) if p not in links), 0))

        def choose():
            path = missing[items.currentRow()]
            name = QFileDialog.getOpenFileName(
                dialog, 'Find ' + path.name, str(self.folder / path.name), REPLAY_FILTER
            )[0]
            if name:
                links[path] = Path(name)
                refresh()

        def folder():
            name = QFileDialog.getExistingDirectory(dialog, 'Match filenames in folder', str(self.folder))
            if name:
                for path in missing:
                    candidate = Path(name) / path.name
                    if candidate.is_file():
                        links[path] = candidate
                refresh()

        refresh()
        box.addLayout(
            row(
                button('Locate…', choose),
                button('Match folder…', folder),
                None,
                button('Cancel', dialog.reject),
                button('Apply links', dialog.accept, True),
            )
        )
        if dialog.exec() and links:
            for c in self.clips:
                c.file = links.get(c.file, c.file)
            self.changed()
            self.reselect()
            self.start_scan()

    def load_ini(self):
        name = QFileDialog.getOpenFileName(
            self, 'Import overrides', str(self.clip.file.parent), 'Settings (*.ini)'
        )[0]
        if name:
            try:
                lines = Path(name).read_text(encoding='utf-8-sig').splitlines()
                options = core.parse_options(
                    line for line in lines if line.strip() and not line.lstrip().startswith('#')
                )
                core.Recording(core.Clip(self.clip.map, self.clip.file, self.clip.options | options))
                self.bulk_options(options)
            except (ValueError, OSError) as exc:
                self.fail(exc)

    def save_ini(self):
        try:
            if not self.clip.options:
                raise ValueError('Set at least one override first.')
            name = QFileDialog.getSaveFileName(
                self, 'Export overrides', str(self.folder / 'overrides.ini'), 'Settings (*.ini)'
            )[0]
            if not name:
                return
            path = Path(name)
            if path.suffix.lower() != '.ini':
                raise ValueError('Choose an .ini file.')
            if path.name.lower().endswith(('.replay.ini', '.gz.ini')) or any(
                path.resolve() == Path(str(c.file) + '.ini').resolve() for c in self.clips
            ):
                raise ValueError('Use Update file defaults to modify a recording’s own settings.')
            core.downloads.save(path, ('\n'.join(self.clip.pairs()) + '\n').encode())
            self.message('Exported overrides  ·  ' + str(path))
        except (ValueError, OSError) as exc:
            self.fail(exc)

    def update_defaults(self):
        try:
            c = self.clip
            if not c.options:
                raise ValueError('Set at least one override first.')
            r = core.Recording(c)
            if not r.valid:
                raise ValueError('Repair the cut before updating file defaults.')
            path = Path(str(c.file) + '.ini')
            stamp = file_stamp(path)
            impacted = [
                str(i + 1)
                for i, other in enumerate(self.clips)
                if i != self.index and other.file == c.file and c.options.keys() - other.options.keys()
            ]
            message = (
                f'Update {path.name} with {", ".join(c.options)}?\n\n'
                'Other cuts inheriting these keys here: '
                + (', '.join(impacted) or 'none')
                + '\nAll projects sharing this file can be affected. Existing defaults will be backed up. '
                'Project undo does not change external files.'
            )
            if (
                QMessageBox.question(
                    self,
                    'Update file defaults',
                    message,
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                    QMessageBox.StandardButton.Cancel,
                )
                != QMessageBox.StandardButton.Yes
            ):
                return
            if stamp != file_stamp(path):
                raise ValueError('File defaults changed on disk. Review them and try again.')
            backup = merge_defaults(path, c)
            self.apply()
            self.message('Updated defaults' + ('  ·  Backup ' + str(backup) if backup else ''))
        except (OSError, ValueError) as exc:
            self.fail(exc)
