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

from tricksurf import config, core
from tricksurf.core import DOWNLOADS, suggested_map
from tricksurf.project import PROJECT_KEYS, load_project, merge_defaults, save_project
from tricksurf.storage import file_stamp, save_bytes
from tricksurf.ui import pages
from tricksurf.ui.pages import save_preferences
from tricksurf.ui.widgets import button, label, row

REPLAY_FILTER = 'TrickSurf recordings (*.replay *.gz);;All files (*)'


def bundled_project(path):
    return path.parent == core.ROOT / 'examples' and path.name in ('first-edit.svrproject', 'double-run.svrproject')


def pack(c):
    return (c.map, c.file, tuple(c.options.items()), tuple(c.comments), c.enabled, tuple(c.markers.items()))


def unpack(c):
    return core.Clip(c[0], c[1], dict(c[2]), list(c[3]), c[4], dict(c[5]))


class WorkspaceController:
    """Own project settings, history, local preferences and recovery files."""

    def __init__(self, window):
        self.window = window
        self.ini_defaults, self.ini_warnings = config.installed_options(core.RUNTIME)
        self.options, self.recents = pages.read_preferences(self.ini_defaults)
        self.profile = {k: str(v) for k, v in config.profile(self.options).items()}
        self.folder = core.ROOT
        self.demo = True
        self.dirty = False
        self.data_dir = pages.SETTINGS.parent
        self.project = self.saved_stamp = None
        self.recovery_dir = self.data_dir / 'recovery'
        self.recovery_file = self.recovered_from = self.recovered_stamp = None
        self.undo_stack = []
        self.redo_stack = []
        self.edit_group = None
        self.global_options = self.options.copy()
        self.autosave_timer = QTimer(window)
        self.autosave_timer.setSingleShot(True)
        self.autosave_timer.timeout.connect(self.autosave)
        window.file_menu = button('File', lambda: None)
        menu = QMenu(window.file_menu)
        window.file_menu.setMenu(menu)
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
                QShortcut(shortcut, window, self.save_current_page if shortcut == 'Ctrl+S' else slot)
        window.undo_btn = button('Undo', self.undo, hint='Ctrl+Z')
        window.redo_btn = button('Redo', self.redo, hint='Ctrl+Shift+Z')
        for seq, action in [
            ('Ctrl+Z', self.undo),
            ('Ctrl+Shift+Z', self.redo),
            ('Ctrl+Y', self.redo),
            ('F11', window.fullscreen),
        ]:
            shortcut = QShortcut(seq, window.workspace_page, action)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)

    def snapshot(self):
        window = self.window
        return (
            tuple(pack(c) for c in window.playlist.clips),
            tuple(window.playlist.tail),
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
        window = self.window
        title = self.project.name if self.project else 'Example' if self.demo else 'Untitled'
        window.setWindowTitle(f'{"● " if self.dirty else ""}{title}  /  TrickSurf Studio')
        if window.pages.currentIndex() == 1:
            window.title.setText('Editor  •' if self.dirty else 'Editor')
            window.title.setToolTip(title + (' · Unsaved edits' if self.dirty else ''))
        window.undo_btn.setEnabled(bool(self.undo_stack))
        window.redo_btn.setEnabled(bool(self.redo_stack))

    def changed(self, group=None):
        """Coalesce typing in one field and share unchanged rows between undo states."""
        window = self.window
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
            self.undo_stack.append((self.previous, window.playlist.index, int(window.playlist.tick)))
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
        window = self.window
        if not source:
            return
        window.playlist.pause()
        dest.append((self.previous, window.playlist.index, int(window.playlist.tick)))
        self.previous, i, tick = source.pop()
        rows, tail, settings = self.previous
        window.playlist.replace_all([unpack(c) for c in rows], list(tail))
        self.restore_options(dict(zip(PROJECT_KEYS, settings)), preserve_drafts=True)
        self.edit_group = None
        window.playlist.rebuild(min(i, len(rows) - 1))
        window.playlist.seek(tick)
        self.mark_dirty()

    def undo(self):
        self.restore_history(self.undo_stack, self.redo_stack)

    def redo(self):
        self.restore_history(self.redo_stack, self.undo_stack)

    def sync_settings_draft(self, source):
        """Mirror the common HUD controls without applying either page's other edits."""
        if not hasattr(self.window, 'svr'):  # Both forms are populated during construction.
            return
        defaults, svr = self.window.defaults, self.window.svr
        changes = {}
        for key, value in defaults.values().items():
            if key in svr.fields:
                other = svr.field_value(key)
                if value != other:
                    changes[key] = value if source is defaults else other
        if changes:
            target = svr if source is defaults else defaults
            target.fill(changes)

    def pending_settings(self):
        forms = (('Defaults', self.window.defaults), ('SVR settings', self.window.svr))
        return ' and '.join(name for name, page in forms if page.pending)

    def refresh_profile(self, values):
        # The viewport holds the same dict for its entire lifetime.
        self.profile.clear()
        self.profile.update({k: str(v) for k, v in config.profile(self.options).items()})
        self.window.defaults.fill(values)
        self.window.svr.fill(values)
        self.window.update_movie_theme()
        self.window.update_mode()

    def restore_options(self, values, *, preserve_drafts=False):
        before = self.options.copy()
        refresh = self.options
        if preserve_drafts:
            # Undo changes the applied movie settings. Leave newer input alone.
            refresh = {
                k: v for k, v in values.items() if before[k] != v and not self.window.svr.has_draft(k)
            }
        self.options.update(values)
        self.window.session.settings_changed(before)
        self.refresh_profile(refresh)

    def save_startup_mode(self, live):
        self.options.update(setup_done=True, auto_live=live)
        self.global_options.update(setup_done=True, auto_live=live)
        self.window.defaults.fill({'auto_live': live})
        save_preferences(self.window)

    def reload_profile(self):
        # Follow changed INI defaults without pinning them as local overrides.
        base, warnings = config.installed_options(core.RUNTIME)
        for key, old in self.ini_defaults.items():
            if self.global_options[key] == old:
                self.global_options[key] = base[key]
        config.resolve_conflicts(self.global_options, warnings)
        self.ini_defaults, self.ini_warnings = base, warnings

    def clear_recovery(self):
        window = self.window
        self.autosave_timer.stop()
        if self.recovery_file:
            try:
                self.recovery_file.unlink(missing_ok=True)
            except OSError as exc:
                window.fail(exc)

    def autosave(self):
        window = self.window
        if not self.dirty:
            return
        try:
            save_project(
                self.recovery_file, window.playlist.clips, window.playlist.tail, self.options, window.playlist.index, window.playlist.tick, self.project
            )
        except (ValueError, OSError) as exc:
            window.fail(f'Autosave failed. Save a project copy now. {exc}')
            self.autosave_timer.start(15000)

    def recoveries(self):
        return sorted(
            (p for p in self.recovery_dir.glob('*.svrproject') if p != self.recovery_file),
            key=lambda p: (file_stamp(p) or (0, 0))[1],
            reverse=True,
        )

    def recover(self):
        window = self.window
        files = self.recoveries()
        if not files:
            window.message('No other recovery copies were found.')
            return
        names = []
        for p in files:
            stamp = file_stamp(p)
            when = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(stamp[1] / 1e9)) if stamp else ''
            names.append(f'{when}    ·    {p.stem[20:] if len(p.stem) > 20 else p.stem}')
        name, ok = QInputDialog.getItem(
            window, 'Recover draft', 'Last autosave. Open a copy and save it as a new project.', names, 0, False
        )
        if ok:
            self.load(files[names.index(name)], recovery=True)

    def discard(self):
        window = self.window
        choice = QMessageBox.StandardButton
        pending = self.pending_settings()
        if pending and QMessageBox.question(
            window,
            'Unapplied settings',
            f'Discard unapplied changes in {pending}?\n'
            'Choose Cancel to return and save settings first.',
            choice.Discard | choice.Cancel,
            choice.Cancel,
        ) != choice.Discard:
            return False
        if not self.dirty:
            self.clear_recovery()
            return True
        result = QMessageBox.question(
            window,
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
        window = self.window
        path = Path(path).absolute()
        is_project = path.suffix.lower() == '.svrproject'
        try:
            if is_project:
                clips, tail, settings, index, tick = load_project(path)
            else:
                clips, tail = core.read_playlist(path)
                settings, index, tick = {}, 0, None
        except (ValueError, OSError) as exc:
            window.fail(exc)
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
        window.session.open_document(recovery)
        self.restore_options({k: settings.get(k, self.global_options[k]) for k in PROJECT_KEYS})
        window.playlist.replace_all(clips, tail)
        self.demo = False
        self.reset_history(recovery)
        window.search.clear()
        window.page(1)
        window.playlist.rebuild(index)
        if tick is not None:
            window.playlist.seek(tick)
        if recovery:
            self.autosave_timer.start(4000)
            window.message('Recovered an offline draft. Save it as a new project to keep editing.')
        else:
            self.remember(path)
        self.update_title()
        return True

    def open_playlist(self, append=False):
        window = self.window
        window.playlist.pause()
        path = QFileDialog.getOpenFileName(
            window,
            'Append' if append else 'Open project or playlist',
            str(self.folder),
            'Studio projects and SVR playlists (*.svrproject *.txt);;All files (*)',
        )[0]
        if path:
            self.load(Path(path), append)

    def save_current_page(self):
        window = self.window
        page = window.pages.currentWidget()
        if page in (window.defaults, window.svr):
            page.save()
        else:
            self.save()

    def save(self):
        window = self.window
        if not self.project or bundled_project(self.project):
            return self.save_as()
        if file_stamp(self.project) != self.saved_stamp:
            window.message('Project changed on disk. Choose another filename.')
            return self.save_as()
        return self.save_to(self.project)

    def save_as(self):
        window = self.window
        window.playlist.pause()
        default = self.project or self.folder / 'Untitled.svrproject'
        if bundled_project(default):
            default = self.folder / 'My edit.svrproject'
        name = QFileDialog.getSaveFileName(
            window, 'Save project as', str(default), 'Studio project (*.svrproject)'
        )[0]
        if not name:
            return False
        path = Path(name)
        if not path.suffix:
            path = path.with_suffix('.svrproject')
            if path.exists():
                window.fail('Choose another filename. That project exists.')
                return False
        return self.save_to(path)

    def save_to(self, path):
        window = self.window
        try:
            if path.suffix.lower() != '.svrproject':
                raise ValueError('Use the .svrproject extension.')
            if self.recovery_file and path.resolve() == self.recovery_file.resolve():
                raise ValueError('Choose a project filename separate from the automatic recovery copy.')
            save_project(path, window.playlist.clips, window.playlist.tail, self.options, window.playlist.index, window.playlist.tick)
        except (OSError, ValueError) as exc:
            window.fail(exc)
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
        window.message('Saved project  ·  ' + str(path))
        return True

    def export_playlist(self):
        window = self.window
        name = QFileDialog.getSaveFileName(
            window, 'Export enabled cuts', str(self.folder / 'playlist-edited.txt'), 'SVR playlist (*.txt)'
        )[0]
        if not name:
            return
        try:
            path = Path(name)
            if path.suffix.lower() != '.txt':
                raise ValueError('Use a .txt filename for SVR.')
            clips = [c for c in window.playlist.clips if c.enabled]
            if not clips:
                raise ValueError('Enable at least one recording.')
            core.write_playlist(path, clips, window.playlist.tail)
            window.message(
                'Exported enabled cuts. Save a project to keep markers, disabled cuts and render settings.'
            )
        except (ValueError, OSError) as exc:
            window.fail(exc)

    def add_marker(self, tick=None):
        window = self.window
        if not window.playlist.rec:
            return
        if tick is None or type(tick) is bool:
            tick = int(window.playlist.tick)
        previous = window.playlist.clip.markers.get(tick, '')
        name, ok = QInputDialog.getText(
            window, f'Marker at tick {tick}', 'Name the marker. Clear its name to remove it.', text=previous
        )
        if not ok:
            return
        window.playlist.set_marker(tick, name.strip())

    def marker_list(self):
        window = self.window
        choices = [f'{t:06d}   {name}' for t, name in sorted(window.playlist.clip.markers.items())]
        if not choices:
            return self.add_marker()
        result, ok = QInputDialog.getItem(
            window, 'Go to marker', 'Source tick and marker name', choices, 0, False
        )
        if ok:
            window.playlist.seek(int(result.split()[0]))

    def ask_map(self, n):
        window = self.window
        names = {entry['bsp'] for entry in core.CATALOG.values()}
        if window.playlist.clip and window.playlist.clip.map:
            names.add(window.playlist.clip.map)
        stem, ok = QInputDialog.getItem(
            window,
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
            window.fail(exc)
            return None

    def new_project(self):
        self.add_file(new_project=True)

    def add_file(self, replace=False, new_project=False):
        window = self.window
        window.playlist.pause()
        if replace:
            name = QFileDialog.getOpenFileName(window, 'Replace recording', str(self.folder), REPLAY_FILTER)[0]
            paths = [name] if name else []
        else:
            paths = QFileDialog.getOpenFileNames(window, 'Add recordings', str(self.folder), REPLAY_FILTER)[0]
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
            window.session.open_document()
            self.restore_options({k: self.global_options[k] for k in PROJECT_KEYS})
            self.demo = True
        self.folder = Path(paths[0]).parent
        if replace:
            window.playlist.replace_recording(new[0])
        else:
            self.append_clips(new)
        if not window.playlist.clip.map:
            window.map.setFocus()
            window.message('Assign a BSP before rendering. You can save this draft now.')

    def relink(self):
        window = self.window
        missing = list(dict.fromkeys(c.file for c in window.playlist.clips if not c.file.is_file()))
        if not missing:
            window.message('All recording files are present.')
            return
        dialog = QDialog(window)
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
                matches = core.match_recordings(Path(name), (c.file for c in window.playlist.clips))
                links.update({path: matches[path] for path in missing if path in matches})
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
            window.playlist.relink(links)

    def load_ini(self):
        window = self.window
        name = QFileDialog.getOpenFileName(
            window, 'Import overrides', str(window.playlist.clip.file.parent), 'Settings (*.ini)'
        )[0]
        if name:
            try:
                lines = Path(name).read_text(encoding='utf-8-sig').splitlines()
                options = core.parse_options(
                    line for line in lines if line.strip() and not line.lstrip().startswith('#')
                )
                core.Recording(core.Clip(window.playlist.clip.map, window.playlist.clip.file, window.playlist.clip.options | options))
                window.playlist.bulk_options(options)
            except (ValueError, OSError) as exc:
                window.fail(exc)

    def save_ini(self):
        window = self.window
        try:
            if not window.playlist.clip.options:
                raise ValueError('Set at least one override first.')
            name = QFileDialog.getSaveFileName(
                window, 'Export overrides', str(self.folder / 'overrides.ini'), 'Settings (*.ini)'
            )[0]
            if not name:
                return
            path = Path(name)
            if path.suffix.lower() != '.ini':
                raise ValueError('Choose an .ini file.')
            if path.name.lower().endswith(('.replay.ini', '.gz.ini')) or any(
                path.resolve() == Path(str(c.file) + '.ini').resolve() for c in window.playlist.clips
            ):
                raise ValueError('Use Update file defaults to modify a recording’s own settings.')
            save_bytes(path, ('\n'.join(window.playlist.clip.pairs()) + '\n').encode())
            window.message('Exported overrides  ·  ' + str(path))
        except (ValueError, OSError) as exc:
            window.fail(exc)

    def update_defaults(self):
        window = self.window
        try:
            c = window.playlist.clip
            if not c.options:
                raise ValueError('Set at least one override first.')
            r = core.Recording(c)
            if not r.valid:
                raise ValueError('Repair the cut before updating file defaults.')
            path = Path(str(c.file) + '.ini')
            stamp = file_stamp(path)
            impacted = [
                str(i + 1)
                for i, other in enumerate(window.playlist.clips)
                if i != window.playlist.index and other.file == c.file and c.options.keys() - other.options.keys()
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
                    window,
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
            window.playlist.apply()
            window.message('Updated defaults' + ('  ·  Backup ' + str(backup) if backup else ''))
        except (OSError, ValueError) as exc:
            window.fail(exc)

    def remember(self, path):
        window = self.window
        self.recents = [path] + [p for p in self.recents if p != path][:7]
        save_preferences(window)

    def settings_changed(self, values):
        window = self.window
        before = self.options.copy()
        self.options.update(values)
        # Project settings travel with the project. Unrelated edits must not
        # silently promote a project's profile to a machine-wide default.
        self.global_options.update(
            {k: v for k, v in values.items() if k not in PROJECT_KEYS or not self.project}
        )
        movie_changed = any(before[k] != self.options[k] for k in PROJECT_KEYS)
        if not self.demo and movie_changed:
            self.changed()
        elif self.demo:
            self.reset_history()
        self.refresh_profile(values)
        window.loop.setChecked(self.options['loop'])
        if movie_changed:
            window.playlist.apply()
        window.session.settings_changed(before)
        message = 'Settings applied. Save the project to keep these edits.' if self.dirty else 'Settings saved.'
        if pending := self.pending_settings():
            message += f' Unapplied changes remain in {pending}.'
        window.message(message)
        save_preferences(window)

    def defaults_for(self, clip):
        # Persist non-stock defaults on new occurrences so saved playlists travel.
        o = self.options
        if (o['speed'], o['smooth'], o['fov'], o['full']) == (1, 100, 0, False):
            return
        try:
            inherited = {
                s.partition('=')[0].strip()
                for s in Path(str(clip.file) + '.ini')
                .read_text(encoding='utf-8-sig', errors='replace')
                .splitlines()
            }
        except FileNotFoundError:
            inherited = set()
        except OSError:
            return  # Never mask unknown file settings.
        for k, value, default in [('speed',o['speed'],1),('fov',o['fov'],0),('smooth',o['smooth'],100),
                                  ('range','full' if o['full'] else 'timed','timed')]:
            if value!=default and k not in inherited:
                clip.options.setdefault(k, str(value))

    def append_clips(self, clips, defaults=True):
        window = self.window
        if defaults:
            for clip in clips:
                self.defaults_for(clip)
        window.page(1)
        if clips and suggested_map(clips[0].file):
            self.remember(clips[0].file)
        if not clips:
            return
        initial = self.demo
        if initial:
            self.project = None
        first = window.playlist.append(clips, replace=initial)
        if initial:
            self.demo = False
            self.reset_history(True)
            self.mark_dirty()
        else:
            self.changed()
        window.search.clear()
        window.playlist.rebuild(first)
        if window.playlist.rec and window.playlist.rec.valid:
            window.message(f'Added {len(clips)} replay(s). Press Play to preview the selected run.')

    def recent(self):
        window = self.window
        window.playlist.pause()
        path = DOWNLOADS / 'editor.txt'
        if not path.is_file():
            path = DOWNLOADS / 'playlist.txt'
        if path.is_file():
            self.load(path, True)
        else:
            window.message('No recent batch. Browse TrickSurf or open an existing playlist.')
