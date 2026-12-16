"""Ordered occurrences, current recording, background scans and playback clock."""

from copy import deepcopy
import math
from threading import Event
import time

from PySide6.QtCore import QItemSelectionModel, Qt, QTimer
from PySide6.QtWidgets import QInputDialog, QLineEdit, QMenu, QVBoxLayout, QWidget

from tricksurf import core
from tricksurf.core import Recording
from tricksurf.engine import frame_tick
from tricksurf.jobs import Inspector, scan
from tricksurf.scene import load_scene
from tricksurf.themes import accent_color
from tricksurf.ui.creative import Curves
from tricksurf.ui.playlist_view import COLUMNS, PlaylistSummary, PlaylistView
from tricksurf.ui.widgets import Worker, button, label, row


class PlaylistController:
    """Own the selected occurrence, playback clock and scan lifetime."""

    def __init__(self, window):
        self.window = window
        self.clips = core.read_playlist(core.ROOT / 'examples/playlist.txt')[0][:1]
        self.tail = []
        self.index = self.tick = 0
        self.rec = self.scene_key = self.opening_tick = None
        self.draft_label = 'Map sketch'
        self.loading = 0
        self.timer = QTimer(window)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.advance)
        self.change_timer = QTimer(window)
        self.change_timer.setSingleShot(True)
        self.change_timer.timeout.connect(self.apply)
        self.inspections = Inspector()
        self.scan_cancel = None
        self.scan_timer = QTimer(window)
        self.scan_timer.setSingleShot(True)
        self.scan_timer.timeout.connect(self.start_scan)
        self.clipboard = None
        self.playlist_playing = self.wait_for_live = False

    @property
    def clip(self):
        return self.clips[self.index] if 0 <= self.index < len(self.clips) else None

    def replace_all(self, clips, tail):
        self.pause()
        self.cancel_scan()
        self.change_timer.stop()
        self.clips, self.tail = clips, tail
        self.index = 0

    def append(self, clips, *, replace):
        if replace:
            self.replace_all([], [])
        first = len(self.clips)
        self.clips.extend(clips)
        return first

    def replace_recording(self, source):
        self.clip.file, self.clip.map = source.file, source.map
        self.window.workspace.changed()
        self.reselect()

    def relink(self, links):
        for clip in self.clips:
            clip.file = links.get(clip.file, clip.file)
        self.window.workspace.changed()
        self.reselect()
        self.start_scan()

    def set_marker(self, tick, name):
        if name:
            self.clip.markers[tick] = name
        else:
            self.clip.markers.pop(tick, None)
        self.window.workspace.changed()
        self.window.timeline.set_markers(self.clip.markers)

    def edit_clip(self, stem, fields, sender):
        self.pause()
        self.clip.map = stem
        for key, value in fields.items():
            if value:
                self.clip.options[key] = value
            else:
                self.clip.options.pop(key, None)
        self.window.workspace.changed((self.index, sender) if sender is not None else None)
        self.change_timer.start(180)

    def clear_overrides(self):
        self.clip.options.clear()
        self.window.workspace.changed()
        self.reselect()

    def cancel_scan(self):
        self.scan_timer.stop()
        if self.scan_cancel:
            self.scan_cancel.set()

    def shutdown(self):
        self.pause()
        self.cancel_scan()
        self.change_timer.stop()

    def live_frame_ready(self, stem):
        if self.wait_for_live and self.clip.map == stem:
            self.wait_for_live = False
            self.window.message(f'Playing clip {self.index + 1} of {len(self.clips)}  ·  {stem}')
            self.play()

    def playlist_panel(self):
        window = self.window
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setSpacing(6)
        layout.setContentsMargins(0, 2, 0, 0)
        window.queue_title = label('Playlist', 'heading')
        window.queue_summary = PlaylistSummary()
        window.search = QLineEdit()
        window.search.setPlaceholderText('Search playlist')
        window.search.setClearButtonEnabled(True)
        window.search.setMaximumWidth(205)
        window.search.textChanged.connect(self.filter_rows)
        window.queue = PlaylistView(window)
        window.bulk = button('Edit selected', lambda: None)
        menu = QMenu(window.bulk)
        for text, slot in [
            ('Copy settings', self.copy_settings),
            ('Paste settings', self.paste_settings),
            ('Assign map…', self.change_maps),
            ('Playback speed…', self.change_speed),
            ('HUD designer…', window.design),
            ('Enable selected', lambda: self.enable_rows(True)),
            ('Disable selected', lambda: self.enable_rows(False)),
            ('Relink missing…', window.workspace.relink),
        ]:
            menu.addAction(text, slot)
        window.preset_menu = menu.addMenu('Apply HUD preset')
        window.preset_menu.aboutToShow.connect(self.preset_list)
        window.bulk.setMenu(menu)
        window.expand = button('↕', self.expand_queue, hint='Expand playlist or return to the preview')
        window.expand.setCheckable(True)
        top = row(
            window.queue_title,
            window.queue_summary,
            window.expand,
            button('Play all', self.play_all),
            button('+ Local replay', window.workspace.add_file),
            button('Browse TrickSurf', window.browse, True),
        )
        top.setStretch(1, 1)
        layout.addLayout(top)
        layout.addWidget(window.queue)
        window.row_tools = [
            button('↑', lambda: self.move(-1), hint='Move selected cuts up'),
            button('↓', lambda: self.move(1), hint='Move selected cuts down'),
            button('Duplicate', self.duplicate),
            button('Remove', self.remove),
            window.bulk,
        ]
        window.queue.selectionModel().selectionChanged.connect(self.update_actions)
        layout.addLayout(row(*window.row_tools, None, window.search))
        return panel

    def preset_list(self):
        window = self.window
        from tricksurf.ui.creative import preset_values, read_presets

        menu = window.preset_menu
        menu.clear()
        try:
            presets = read_presets(window.workspace.data_dir / 'hud-presets.json')
        except (ValueError, OSError) as exc:
            window.fail(exc)
            return

        def apply(values):
            try:
                rows = self.selected_rows()
                if rows:
                    self.bulk_options(preset_values(values, self.clips[rows[0]]), rows)
            except (OSError, ValueError) as exc:
                window.fail(exc)

        for name, values in sorted(presets.items()):
            menu.addAction(name.replace('&', '&&'), lambda checked=False, v=values: apply(v))
        if not presets:
            menu.addAction('Create a preset…', window.design)

    def expand_queue(self, expand):
        window = self.window
        window.splitter.widget(0).setVisible(not expand)
        if expand:
            self.show_inspector = window.inspector_panel.isVisible()
            window.inspector_panel.hide()
        else:
            window.inspector_panel.setVisible(self.show_inspector)

    def selected_rows(self):
        window = self.window
        return sorted(
            i.row() for i in window.queue.selectionModel().selectedRows() if not window.queue.isRowHidden(i.row())
        )

    def update_actions(self, *_):
        window = self.window
        selected = bool(self.selected_rows())
        for tool in window.row_tools:
            tool.setEnabled(selected)

    def filter_rows(self, *_):
        window = self.window
        text = window.search.text().casefold().strip()
        model = window.queue.model()
        for i, c in enumerate(model.clips):
            hidden = bool(text and text not in (' '.join(model.values(i)) + ' ' + str(c.file)).casefold())
            if hidden != window.queue.isRowHidden(i):
                window.queue.setRowHidden(i, hidden)
        self.update_actions()

    def describe(self, i):
        window = self.window
        self.cancel_scan()
        self.scan_timer.start(90)
        model = window.queue.model()
        if i < len(model.clips):
            model.dataChanged.emit(model.index(i, 0), model.index(i, len(COLUMNS) - 1))

    def start_scan(self):
        window = self.window
        self.cancel_scan()
        self.scan_cancel = cancel = Event()
        fps = window.workspace.options['fps']
        clips = [core.Clip(c.map, c.file, c.options.copy(), enabled=c.enabled) for c in self.clips]

        def ready(result):
            if cancel.is_set() or not result:
                return
            model = window.queue.model()
            model.records, model.frames = result
            model.dataChanged.emit(model.index(0, 0), model.index(len(clips) - 1, len(COLUMNS) - 1))
            active = [c.map.casefold() for c in clips if c.enabled]
            changes = sum(a != b for a, b in zip(active, active[1:]))
            total = sum(model.frames)
            errors = sum(bool(c.enabled and r.problem) for c, r in zip(clips, model.records))
            window.queue_summary.update_counts(total, fps, changes, errors)
            self.filter_rows()

        Worker(
            window,
            lambda _: scan(clips, fps, self.inspections, cancel),
            ready,
            lambda _: None,
            lambda msg: None if cancel.is_set() else window.fail(msg),
        ).start()

    def rebuild(self, i, rows=()):
        window = self.window
        window.queue.blockSignals(True)
        window.queue.model().reset_rows()
        window.queue.setCurrentRow(i)
        flags = QItemSelectionModel.SelectionFlag
        for n in rows:
            window.queue.selectionModel().select(window.queue.model().index(n, 0), flags.Select | flags.Rows)
        window.queue.blockSignals(False)
        window.queue_title.setText(f'Playlist  ·  {len(self.clips)}')
        window.queue_summary.checking()
        self.filter_rows()
        self.select(i)

    def move_to(self, target):
        window = self.window
        rows = self.selected_rows()
        if not rows:
            return
        selected = set(rows)
        remaining = [c for i, c in enumerate(self.clips) if i not in selected]
        pos = target - sum(i < target for i in rows)
        remaining[pos:pos] = [self.clips[i] for i in rows]
        if all(a is b for a, b in zip(remaining, self.clips)):
            return
        current = pos + (rows.index(self.index) if self.index in rows else 0)
        self.clips = remaining
        window.workspace.changed()
        self.rebuild(current, range(pos, pos + len(rows)))

    def move(self, delta):
        window = self.window
        rows = self.selected_rows()
        if not rows:
            return
        if 0 <= rows[0] + delta and rows[-1] + delta < len(self.clips):
            for i in rows if delta < 0 else reversed(rows):
                self.clips[i], self.clips[i + delta] = self.clips[i + delta], self.clips[i]
            window.workspace.changed()
            self.rebuild((self.index if self.index in rows else rows[0]) + delta, [i + delta for i in rows])

    def duplicate(self):
        window = self.window
        rows = self.selected_rows()
        if not rows:
            return
        copies = [deepcopy(self.clips[i]) for i in rows]
        for c in copies:
            c.comments = []
        start = rows[-1] + 1
        self.clips[start:start] = copies
        window.workspace.changed()
        self.rebuild(start, range(start, start + len(copies)))

    def remove(self):
        window = self.window
        rows = set(self.selected_rows())
        if not rows:
            return
        if len(rows) == len(self.clips):
            window.message('Keep one recording or start a new project.')
            return
        self.clips = [c for i, c in enumerate(self.clips) if i not in rows]
        window.workspace.changed()
        self.rebuild(min(min(rows), len(self.clips) - 1))

    def enable_rows(self, enabled, rows=None):
        window = self.window
        for i in rows or self.selected_rows():
            self.clips[i].enabled = enabled
        window.workspace.changed()
        self.describe(self.index)

    def copy_settings(self):
        window = self.window
        rows = self.selected_rows()
        if not rows:
            return
        index = self.index if self.index in rows else rows[0]
        self.clipboard = self.clips[index].options.copy()
        window.message('Copied clip overrides. Paste merges these settings into each selected cut.')

    def paste_settings(self):
        window = self.window
        if self.clipboard is None:
            window.message('Copy settings from a clip first.')
            return
        self.bulk_options(self.clipboard)

    def bulk_options(self, values, rows=None):
        window = self.window
        for i in rows or self.selected_rows():
            self.clips[i].options.update(values)
        window.workspace.changed()
        self.reselect()

    def change_speed(self):
        window = self.window
        speed, ok = QInputDialog.getDouble(
            window, 'Playback speed', 'Export speed for selected cuts', 1.0, 0.1, 4.0, 3
        )
        if ok:
            self.bulk_options({'speed': f'{speed:g}', 'speed_keys': 'auto'})

    def change_maps(self):
        window = self.window
        stem = window.workspace.ask_map(len(self.selected_rows()))
        if stem:
            for i in self.selected_rows():
                self.clips[i].map = stem
            window.workspace.changed()
            self.reselect()

    def play_all(self):
        window = self.window
        if self.playlist_playing:
            self.pause()
            return
        window.session.stop_review()
        self.next_enabled(-1)

    def next_enabled(self, after):
        window = self.window
        rows = [i for i, c in enumerate(self.clips) if c.enabled]
        i = next((n for n in rows if n > after), None)
        if i is None and rows and window.loop.isChecked():
            i = rows[0]
        if i is None:
            self.pause()
            if not rows:
                window.message('Enable one or more cuts first.')
            elif after >= 0 and self.rec and self.rec.valid:
                self.seek(self.rec.end)
                window.message('Reached the end of the playlist.')
            return
        window.search.clear()
        window.queue.setCurrentRow(i)
        if not self.rec or not self.rec.valid:
            self.pause()
            window.fail(f'Cannot play clip {i + 1}. Repair or disable it to continue.')
            return
        self.seek(self.rec.start)
        self.playlist_playing = True
        if (
            window.session.live_wanted
            and not window.session.manual_offline
            and window.session.setup_done
            and self.clip.map
            and not window.workspace.demo
            and not window.session.rendering
            and not window.production.batch_active
        ):
            # Do not burn through a short cut while CS:S loads its next map.
            self.wait_for_live = True
            window.play_btn.setText('Ⅱ  Pause')
            window.message('Waiting for the first live frame of clip ' + str(i + 1) + '…')
            if not window.session.job or window.session.job.cancel.is_set():
                window.session.schedule_live()
            return
        self.play()

    def reselect(self):
        tick = self.tick
        self.select(self.index)
        self.seek(int(tick))

    def select(self, i):
        window = self.window
        if not 0 <= i < len(self.clips):
            return
        self.pause()
        self.index = i
        window.clip_title.setText(f'Clip {i+1:02d}')
        window.path.setText(window.path.fontMetrics().elidedText(self.clip.file.name, Qt.TextElideMode.ElideMiddle, 211))
        window.path.setToolTip(str(self.clip.file))
        window.map.setText(self.clip.map)
        window.map.setCursorPosition(0)
        for key in window.fields:
            window.set_field(key, self.clip.options.get(key,''))
        self.apply(True)
        if not window.workspace.demo and window.session.live_wanted and not window.session.decoder:
            window.session.schedule_live()

    def apply(self, rewind=False):
        window = self.window
        self.change_timer.stop()
        self.pause()
        window.session.prepare_clip(self.clip, rewind)
        if not window.session.rendering:
            window.message('Drag to scrub   ·   Space to play   ·   ← / → step one tick   ·   I / O set the cut')
        try:
            unknown = self.clip.options.keys() - window.fields.keys() - {'hud_layout', 'camera', *Curves.TYPES}
            if unknown:
                raise ValueError('Unknown option: '+', '.join(unknown))
            self.rec = Recording(self.clip)
        except (ValueError, OSError) as error:
            self.rec = None
            window.fail(error)
        rec = self.rec
        data = rec.graph() if rec else []
        window.view.set_data(rec, data)
        window.timeline.set_data(rec, data, self.clip.file, self.clip.markers)
        window.play_btn.setEnabled(bool(rec and rec.valid))
        window.position.setEnabled(bool(rec))
        self.describe(self.index)
        for k in ('speed', 'fov'):
            window.fields[k].setEnabled(True)
            window.fields[k].setToolTip('')
        window.curves_btn.setText('Camera, speed && freezes…')
        if not rec:
            window.metadata.setText('Check this file and its settings.')
            window.cut.clear()
            window.clock.clear()
            return
        info = rec.info
        active = sum(
            bool(info[k])
            for k in Curves.TYPES
            if not k.startswith('camera_') or info['camera'] == 'cinematic'
        )
        if active:
            window.curves_btn.setText(f'Camera, speed && freezes…  ({active})')
        for k in ('speed', 'fov'):
            if info[k + '_keys']:
                window.fields[k].setEnabled(False)
                window.fields[k].setToolTip(
                    'This value follows keyframes. Clear that track in Camera, speed & freezes to edit a constant value.'
                )
        theme = info['hud_theme'] or window.workspace.options['theme']
        window.accent = accent_color(theme, info['accent'])
        window.swatch.setStyleSheet(f'background:{window.accent};')
        window.theme_picker.setValue(theme)
        window.metadata.setText(f"Source  0–{rec.count-1}    ·    Timed  {info['timed_start']}–{info['timed_end']}    ·    100 Hz")
        window.cut.setText(
            f'{rec.start} – {rec.end}   ·   {rec.duration_ms / 1000:.3f} s' if rec.valid else 'Invalid cut'
        )
        window.cut.setToolTip(window.cut.text())
        if not rec.valid:
            window.fail('Choose ordered ticks within the source recording or click Full to reset the cut.')
        for key in window.fields.keys() - window.choice_keys:
            value = info[key]
            if key.startswith('fade') and value == -1:
                value = window.workspace.profile.get('playlist_fade_ms', '240')
            if key == 'fov' and not value:
                value = 'Game'
            if key == 'accent':
                value = window.accent
            if key in ('speed', 'fov') and info[key + '_keys']:
                value = 'Keyframed'
            window.fields[key].setPlaceholderText(str(value) or 'From record')
        window.position.blockSignals(True)
        window.position.setRange(0, rec.count-1)
        window.position.blockSignals(False)
        start = rec.start
        if rewind and window.session.live_wanted and rec.valid and window.fades.isChecked() and not window.session.decoder:
            # Start on a visible frame even when the opening sample is black.
            ms = info['fade_in_ms'] if info['fade_in_ms'] >= 0 else window.workspace.options['fade']
            clear_at = min(ms,rec.duration_ms/4)
            start = min(rec.end, math.ceil(rec.at_ms(clear_at)))
        self.seek(start if rewind else int(self.tick))
        self.opening_tick = start if rewind and start != rec.start else None
        if self.clip.map != self.scene_key:
            self.load_map(self.clip.map)
            if window.session.live_wanted:
                window.session.schedule_live()

    def load_map(self, stem):
        window = self.window
        self.scene_key = stem
        window.view.scene = None
        if not window.session.job and not window.session.decoder:
            window.scene_label.setText('Loading BSP…')
        if not stem:
            self.draft_label = 'Choose a map'
            window.scene_label.setText(self.draft_label)
            return
        if self.loading:
            return  # Complete the active read, then load only the latest selection.
        self.loading += 1

        def sketch(report):
            try:
                return load_scene(stem)
            except FileNotFoundError:
                # The examples can be scrubbed before the game is installed.
                return None

        def complete(scene=None, error=''):
            self.loading -= 1
            if window.closing:
                return
            if self.scene_key and self.scene_key != stem:
                self.load_map(self.scene_key)
            elif self.scene_key == stem:
                window.view.scene = scene
                self.draft_label = 'Map sketch' if scene else 'Route only'
                if not window.session.job and not window.session.decoder:
                    window.scene_label.setText(self.draft_label)
                hint = ('Live CS:S includes the SVR compositor. Final preview also includes video compression.'
                        if scene else f'Install {stem}.bsp in CS:S for a 3D preview. You can still scrub the route.')
                window.scene_label.setToolTip(error or hint)
                if error:
                    window.fail(error)
                window.view.update()
        Worker(window, sketch, complete, window.message, lambda err: complete(error=err)).start()

    def scrub(self, tick):
        window = self.window
        window.view.setFocus()
        self.seek(tick)

    def seek(self, tick):
        self.opening_tick = None
        self.pause()
        if self.rec:
            self.display(max(0, min(tick, self.rec.count-1)))

    def display(self, tick, fade=0, milliseconds=None):
        window = self.window
        if window.session.decoder and self.rec.valid and self.rec.start <= tick <= self.rec.end:
            if milliseconds is None:
                milliseconds = self.rec.time_at(tick)
            tick = frame_tick(
                self.rec, math.floor(milliseconds * window.workspace.options['fps'] / 1000 + 1e-8), window.workspace.options
            )
        self.tick = window.view.tick = tick
        window.view.fade = fade
        window.view.pose = self.rec.sample(tick, self.timer.isActive())
        window.session.send_pose(milliseconds)
        window.view.update()
        window.position.blockSignals(True)
        window.position.setValue(int(tick))
        window.position.blockSignals(False)
        window.clock.setText(f'{int(tick)//6000:02d}:{int(tick)//100%60:02d}.{int(tick)%100:02d}')
        window.timeline.show_tick(tick)

    def rate_changed(self):
        window = self.window
        if self.timer.isActive():
            now = time.monotonic()
            self.started = now - (now - self.started) * self.play_rate / window.preview_speed.currentData()
        self.play_rate = window.preview_speed.currentData()

    def pause(self):
        window = self.window
        self.wait_for_live = False
        self.playlist_playing = False
        self.timer.stop()
        window.play_btn.setText('▶  Play')
        window.view.fade = 0
        window.view.update()

    def play(self):
        window = self.window
        if self.wait_for_live or self.timer.isActive():
            self.pause()
            return
        if self.change_timer.isActive():
            self.apply()
        rec = self.rec
        if not rec or not rec.valid:
            return
        offset = 0
        if window.session.decoder and window.output_position.value() < window.output_position.maximum():
            offset = window.output_position.value()*1000/window.workspace.options['fps']
        elif self.opening_tick is None and rec.start < self.tick < rec.end:
            offset = rec.time_at(self.tick)
        self.opening_tick = None
        self.play_rate = window.preview_speed.currentData()
        self.started = time.monotonic() - offset / (1000 * self.play_rate)
        window.play_btn.setText('Ⅱ  Pause')
        self.timer.start()
        self.advance()

    def advance(self):
        window = self.window
        rec = self.rec
        elapsed = (time.monotonic() - self.started) * 1000 * self.play_rate
        if elapsed >= rec.duration_ms:
            if self.playlist_playing:
                self.next_enabled(self.index)
                return
            if not window.loop.isChecked():
                if window.session.decoder:
                    window.session.seek_frame(window.output_position.maximum())
                else:
                    self.seek(rec.end)
                return
            elapsed %= rec.duration_ms
        fade = 0
        for key, distance in [('fade_in_ms', elapsed), ('fade_out_ms', rec.duration_ms-elapsed)]:
            length = rec.info[key]
            if length < 0:
                length = int(window.workspace.profile.get('playlist_fade_ms', 240))
            if length:
                fade = max(fade, 1-distance/min(length, rec.duration_ms/4))
        self.display(rec.at_ms(elapsed), fade, elapsed)
