"""Playlist view and edits on occurrences. The table never owns recording data."""

from collections import OrderedDict
from copy import deepcopy
from threading import Event

from PySide6.QtCore import (
    QAbstractTableModel,
    QItemSelectionModel,
    QMimeData,
    QModelIndex,
    QPointF,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import (
    QColor,
    QDrag,
    QIcon,
    QImage,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QSizePolicy,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from tricksurf import core
from tricksurf.jobs import Inspector, scan
from tricksurf.scene import load_scene
from tricksurf.ui.widgets import Worker, button, label, row

R = Qt.ItemDataRole
FLAG = Qt.ItemFlag
COLUMNS = ('On', 'Shot', 'Trick / Surfer', 'Map', 'In – Out', 'Speed', 'Duration', 'Theme', 'Status')
MIME = 'application/x-svr-playlist-rows'


def duration(seconds):
    minutes, seconds = divmod(round(seconds * 1000), 60000)
    return f'{minutes}:{seconds / 1000:06.3f}'


def route_icon(points):
    image = QPixmap(100, 52)
    image.fill(QColor('#0d151f'))
    image.setDevicePixelRatio(2)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    xs, ys = zip(*points)
    sx, sy = min(xs), min(ys)
    width, height = max(xs) - sx, max(ys) - sy
    scale = min(42 / max(1, width), 18 / max(1, height))
    line = QPolygonF(
        [QPointF(25 + (x - sx - width / 2) * scale, 13 - (y - sy - height / 2) * scale) for x, y in points]
    )
    p.setPen(QPen(QColor('#83ddf9'), 1.35))
    p.drawPolyline(line)
    p.setPen(Qt.PenStyle.NoPen)
    for i, color in ((0, '#9beaba'), (len(points) - 1, '#ffc078')):
        p.setBrush(QColor(color))
        p.drawEllipse(line[i], 2, 2)
    p.end()
    return QIcon(image)


class PlaylistSummary(QLabel):
    """Fit one or two lines as the inspector and window change size."""

    def __init__(self):
        super().__init__('Checking…')
        self.setObjectName('muted')
        self.counts = None
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()

    def checking(self):
        self.counts = None
        self.setText('Checking…')
        self.setToolTip('')

    def update_counts(self, frames, fps, changes, errors):
        self.counts = frames, fps, changes, errors
        self.arrange()

    def arrange(self):
        if not self.counts:
            return
        frames, fps, changes, errors = self.counts
        length = duration(frames / fps)
        primary = f'{length} · {frames:,} frames'
        other = f'{changes} map change' + ('s' if changes != 1 else '')
        if errors:
            other += f' · {errors} issue' + ('s' if errors != 1 else '')
        full = primary + ' · ' + other
        self.setToolTip(full)
        fits = lambda text: self.fontMetrics().horizontalAdvance(text) <= self.width()
        if fits(full):
            self.setText(full)
        else:
            if not fits(primary):
                primary = f'{length} · {frames:,} fr'
            if not fits(other):
                other = f'{changes} changes · {errors} issues'
            self.setText(primary + '\n' + other)


class PlaylistModel(QAbstractTableModel):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.clips = []
        self.records = []
        self.frames = []
        self.icons = {}
        self.shots = OrderedDict()
        self.pending = set()
        self.in_flight = False
        self.load_timer = QTimer(self)
        self.load_timer.setSingleShot(True)
        self.load_timer.timeout.connect(self.load_shots)

    def load_shots(self):
        if self.in_flight or not self.pending or self.window.closing:
            return
        if self.window.loading:
            self.load_timer.start(150)
            return
        self.in_flight = True
        requested, self.pending = self.pending, set()

        def render(_):
            # Only project the visible rows. Missing BSPs retain route icons.
            result = {}
            for key in sorted(requested):
                if self.window.closing:
                    break
                stem, pose, fov = key
                try:
                    scene = load_scene(stem)
                    result[key] = scene.draw(core.Pose.from_buffer_copy(pose), fov, 96, 54)
                except (OSError, ValueError):
                    result[key] = None
            return result

        def ready(result):
            self.in_flight = False
            for key, buffer in result.items():
                icon = None
                if buffer:
                    pix = QPixmap.fromImage(QImage(buffer, 96, 54, QImage.Format.Format_RGB32))
                    pix.setDevicePixelRatio(2)
                    icon = QIcon(pix)
                self.shots[key] = icon
                self.pending.discard(key)
            while len(self.shots) > 512:
                self.shots.popitem(last=False)
            if not self.window.closing:
                self.window.queue.viewport().update()
                if self.pending:
                    self.load_timer.start(80)

        Worker(self.window, render, ready, lambda _: None, lambda _: ready(dict.fromkeys(requested))).start()

    def reset_rows(self):
        self.beginResetModel()
        self.clips = list(self.window.clips)
        self.records = []
        self.frames = []
        self.icons.clear()
        self.pending.clear()
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.clips)

    def columnCount(self, parent=QModelIndex()):
        return len(COLUMNS)

    def headerData(self, section, orientation, role=R.DisplayRole):
        if role == R.DisplayRole:
            return COLUMNS[section] if orientation == Qt.Orientation.Horizontal else str(section + 1)

    def flags(self, index):
        if not index.isValid():
            return FLAG.ItemIsDropEnabled
        flags = FLAG.ItemIsEnabled | FLAG.ItemIsSelectable | FLAG.ItemIsDragEnabled
        if index.column() == 0:
            flags |= FLAG.ItemIsUserCheckable
        return flags

    def setData(self, index, value, role=R.EditRole):
        if index.isValid() and role == R.CheckStateRole:
            self.window.enable_rows(Qt.CheckState(value) == Qt.CheckState.Checked, [index.row()])
            return True
        return False

    def values(self, i):
        c = self.clips[i]
        r = self.records[i] if i < len(self.records) else None
        info = r.info if r else {}
        title = info.get('title') or c.options.get('title') or c.file.stem
        player = info.get('player') or c.options.get('player')
        speed = f'{info["speed"]:g}×' if info else c.options.get('speed', '')
        if info.get('speed_keys'):
            speed = 'Variable'
        timing = (
            f'{info["start"]} – {info["end"]}'
            if info
            else ' – '.join(c.options.get(k, '?') for k in ('start', 'end'))
        )
        theme = info.get('hud_theme') or c.options.get('hud_theme') or self.window.options['theme']
        status = 'Disabled' if not c.enabled else 'Checking…' if not r else r.problem or 'Ready'
        length = (
            duration(self.frames[i] / self.window.options['fps']) if r and c.enabled and r.timing else '—'
        )
        return (
            '',
            '',
            title + (' / ' + player if player else ''),
            c.map,
            timing,
            speed,
            length,
            theme.title(),
            status,
        )

    def data(self, index, role=R.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.clips):
            return
        i, k = index.row(), index.column()
        c = self.clips[i]
        r = self.records[i] if i < len(self.records) else None
        if role == R.DisplayRole:
            return self.values(i)[k]
        if role == R.CheckStateRole and k == 0:
            return Qt.CheckState.Checked if c.enabled else Qt.CheckState.Unchecked
        if role == R.DecorationRole and k == 1 and r and r.thumbnail:
            key = (c.map, *r.camera)
            if c.map and r.camera and key not in self.shots:
                self.pending.add(key)
                if not self.load_timer.isActive() and not self.in_flight:
                    self.load_timer.start(85)
            if self.shots.get(key):
                self.shots.move_to_end(key)
                return self.shots[key]
            if r.thumbnail not in self.icons:
                self.icons[r.thumbnail] = route_icon(r.thumbnail)
            return self.icons[r.thumbnail]
        if role == R.ForegroundRole:
            if not c.enabled:
                return QColor('#8194a5')
            if k == 8 and r:
                return QColor('#ffac96' if r.problem else '#9ae1c2')
        if role == R.ToolTipRole:
            frames = f'{self.frames[i]:,} frames' if r else ''
            return '\n'.join(filter(None, (self.values(i)[k], str(c.file), frames, r.problem if r else '')))


class PlaylistView(QTableView):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setModel(PlaylistModel(window))
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setIconSize(QSize(50, 26))
        self.verticalHeader().setDefaultSectionSize(29)
        self.horizontalHeader().setFixedHeight(29)
        self.setStyleSheet(
            'QHeaderView::section{padding:2px;font-size:12px;} QTableView{font-size:13px;} QTableView::item{padding:1px 2px;}'
        )
        self.horizontalHeader().setMinimumSectionSize(26)
        for i, w in enumerate((38, 59, 170, 123, 91, 76, 100, 72, 99)):
            self.setColumnWidth(i, w)
        self.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.setShowGrid(False)
        self.setMinimumHeight(88)
        self.setAlternatingRowColors(True)
        self.selectionModel().currentRowChanged.connect(self.current_changed)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = self.viewport().width() < 810
        if getattr(self, 'compact', None) != compact:
            self.compact = compact
            sizes = (
                (30, 54, 120, 82, 76, 58, 81, 59, 74) if compact else (38, 59, 170, 117, 88, 71, 97, 72, 96)
            )
            for i, w in enumerate(sizes):
                if i != 2:
                    self.setColumnWidth(i, w)

    def current_changed(self, current, _):
        if current.isValid() and not self.signalsBlocked():
            self.window.select(current.row())

    def setCurrentRow(self, i):
        if 0 <= i < self.model().rowCount():
            index = self.model().index(i, 2)
            flags = QItemSelectionModel.SelectionFlag
            self.selectionModel().setCurrentIndex(index, flags.ClearAndSelect | flags.Rows)
            self.scrollTo(index)

    def startDrag(self, actions):
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(MIME, b'rows')
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.MoveAction)

    def dragEnterEvent(self, event):
        if event.source() is self and event.mimeData().hasFormat(MIME):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if event.source() is self:
            event.acceptProposedAction()
            y = event.position().y()
            bar = self.verticalScrollBar()
            if y < 18:
                bar.setValue(bar.value() - 1)
            elif y > self.viewport().height() - 18:
                bar.setValue(bar.value() + 1)
            self.drop_y = self.drop_at(event)[1]
            self.viewport().update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if getattr(self, 'drop_y', None) is not None:
            p = QPainter(self.viewport())
            p.fillRect(0, self.drop_y - 1, self.viewport().width(), 2, QColor('#91e4ff'))
            p.end()

    def dragLeaveEvent(self, event):
        self.drop_y = None
        self.viewport().update()

    def drop_at(self, event):
        i = self.rowAt(int(event.position().y()))
        if i < 0:
            n = self.model().rowCount()
            return n, self.rowViewportPosition(n - 1) + self.rowHeight(n - 1)
        y, h = self.rowViewportPosition(i), self.rowHeight(i)
        return (i, y) if event.position().y() < y + h / 2 else (i + 1, y + h)

    def dropEvent(self, event):
        self.dragLeaveEvent(event)
        if event.source() is self and event.mimeData().hasFormat(MIME):
            self.window.move_to(self.drop_at(event)[0])
            event.acceptProposedAction()


class Playlist:
    def playlist_panel(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setSpacing(6)
        layout.setContentsMargins(0, 2, 0, 0)
        self.queue_title = label('Playlist', 'heading')
        self.queue_summary = PlaylistSummary()
        self.search = QLineEdit()
        self.search.setPlaceholderText('Search playlist')
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(205)
        self.search.textChanged.connect(self.filter_rows)
        self.queue = PlaylistView(self)
        self.inspections = Inspector()
        self.scan_cancel = None
        self.scan_timer = QTimer(self)
        self.scan_timer.setSingleShot(True)
        self.scan_timer.timeout.connect(self.start_scan)
        self.clipboard = None
        self.playlist_playing = False
        self.wait_for_live = False
        self.bulk = button('Edit selected', lambda: None)
        menu = QMenu(self.bulk)
        for text, slot in [
            ('Copy settings', self.copy_settings),
            ('Paste settings', self.paste_settings),
            ('Assign map…', self.change_maps),
            ('Playback speed…', self.change_speed),
            ('HUD designer…', self.design),
            ('Enable selected', lambda: self.enable_rows(True)),
            ('Disable selected', lambda: self.enable_rows(False)),
            ('Relink missing…', self.relink),
        ]:
            menu.addAction(text, slot)
        self.preset_menu = menu.addMenu('Apply HUD preset')
        self.preset_menu.aboutToShow.connect(self.preset_list)
        self.bulk.setMenu(menu)
        self.expand = button('↕', self.expand_queue, hint='Expand playlist or return to the preview')
        self.expand.setCheckable(True)
        top = row(
            self.queue_title,
            self.queue_summary,
            self.expand,
            button('Play all', self.play_all),
            button('+ Local replay', self.add_file),
            button('Browse TrickSurf', self.browse, True),
        )
        top.setStretch(1, 1)
        layout.addLayout(top)
        layout.addWidget(self.queue)
        self.row_tools = [
            button('↑', lambda: self.move(-1), hint='Move selected cuts up'),
            button('↓', lambda: self.move(1), hint='Move selected cuts down'),
            button('Duplicate', self.duplicate),
            button('Remove', self.remove),
            self.bulk,
        ]
        self.queue.selectionModel().selectionChanged.connect(self.update_actions)
        layout.addLayout(row(*self.row_tools, None, self.search))
        return panel

    def preset_list(self):
        from tricksurf.ui.creative import preset_values, read_presets

        menu = self.preset_menu
        menu.clear()
        try:
            presets = read_presets(self.data_dir / 'hud-presets.json')
        except (ValueError, OSError) as exc:
            self.fail(exc)
            return

        def apply(values):
            try:
                rows = self.selected_rows()
                if rows:
                    self.bulk_options(preset_values(values, self.clips[rows[0]]), rows)
            except (OSError, ValueError) as exc:
                self.fail(exc)

        for name, values in sorted(presets.items()):
            menu.addAction(name.replace('&', '&&'), lambda checked=False, v=values: apply(v))
        if not presets:
            menu.addAction('Create a preset…', self.design)

    def expand_queue(self, expand):
        self.splitter.widget(0).setVisible(not expand)
        if expand:
            self.show_inspector = self.inspector_panel.isVisible()
            self.inspector_panel.hide()
        else:
            self.inspector_panel.setVisible(self.show_inspector)

    def selected_rows(self):
        return sorted(
            i.row() for i in self.queue.selectionModel().selectedRows() if not self.queue.isRowHidden(i.row())
        )

    def update_actions(self, *_):
        selected = bool(self.selected_rows())
        for tool in self.row_tools:
            tool.setEnabled(selected)

    def filter_rows(self, *_):
        text = self.search.text().casefold().strip()
        model = self.queue.model()
        for i, c in enumerate(model.clips):
            hidden = bool(text and text not in (' '.join(model.values(i)) + ' ' + str(c.file)).casefold())
            if hidden != self.queue.isRowHidden(i):
                self.queue.setRowHidden(i, hidden)
        self.update_actions()

    def describe(self, i):
        if self.scan_cancel:
            self.scan_cancel.set()
        self.scan_timer.start(90)
        model = self.queue.model()
        if i < len(model.clips):
            model.dataChanged.emit(model.index(i, 0), model.index(i, len(COLUMNS) - 1))

    def start_scan(self):
        if self.scan_cancel:
            self.scan_cancel.set()
        self.scan_cancel = cancel = Event()
        fps = self.options['fps']
        clips = [core.Clip(c.map, c.file, c.options.copy(), enabled=c.enabled) for c in self.clips]

        def ready(result):
            if cancel.is_set() or not result:
                return
            model = self.queue.model()
            model.records, model.frames = result
            model.dataChanged.emit(model.index(0, 0), model.index(len(clips) - 1, len(COLUMNS) - 1))
            active = [c.map.casefold() for c in clips if c.enabled]
            changes = sum(a != b for a, b in zip(active, active[1:]))
            total = sum(model.frames)
            errors = sum(bool(c.enabled and r.problem) for c, r in zip(clips, model.records))
            self.queue_summary.update_counts(total, fps, changes, errors)
            self.filter_rows()

        Worker(
            self,
            lambda _: scan(clips, fps, self.inspections, cancel),
            ready,
            lambda _: None,
            lambda msg: None if cancel.is_set() else self.fail(msg),
        ).start()

    def rebuild(self, i, rows=()):
        self.queue.blockSignals(True)
        self.queue.model().reset_rows()
        self.queue.setCurrentRow(i)
        flags = QItemSelectionModel.SelectionFlag
        for n in rows:
            self.queue.selectionModel().select(self.queue.model().index(n, 0), flags.Select | flags.Rows)
        self.queue.blockSignals(False)
        self.queue_title.setText(f'Playlist  ·  {len(self.clips)}')
        self.queue_summary.checking()
        self.filter_rows()
        self.select(i)

    def move_to(self, target):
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
        self.changed()
        self.rebuild(current, range(pos, pos + len(rows)))

    def move(self, delta):
        rows = self.selected_rows()
        if not rows:
            return
        if 0 <= rows[0] + delta and rows[-1] + delta < len(self.clips):
            for i in rows if delta < 0 else reversed(rows):
                self.clips[i], self.clips[i + delta] = self.clips[i + delta], self.clips[i]
            self.changed()
            self.rebuild((self.index if self.index in rows else rows[0]) + delta, [i + delta for i in rows])

    def duplicate(self):
        rows = self.selected_rows()
        if not rows:
            return
        copies = [deepcopy(self.clips[i]) for i in rows]
        for c in copies:
            c.comments = []
        start = rows[-1] + 1
        self.clips[start:start] = copies
        self.changed()
        self.rebuild(start, range(start, start + len(copies)))

    def remove(self):
        rows = set(self.selected_rows())
        if not rows:
            return
        if len(rows) == len(self.clips):
            self.message('Keep one recording or start a new project.')
            return
        self.clips = [c for i, c in enumerate(self.clips) if i not in rows]
        self.changed()
        self.rebuild(min(min(rows), len(self.clips) - 1))

    def enable_rows(self, enabled, rows=None):
        for i in rows or self.selected_rows():
            self.clips[i].enabled = enabled
        self.changed()
        self.describe(self.index)

    def copy_settings(self):
        rows = self.selected_rows()
        if not rows:
            return
        index = self.index if self.index in rows else rows[0]
        self.clipboard = self.clips[index].options.copy()
        self.message('Copied clip overrides. Paste merges these settings into each selected cut.')

    def paste_settings(self):
        if self.clipboard is None:
            self.message('Copy settings from a clip first.')
            return
        self.bulk_options(self.clipboard)

    def bulk_options(self, values, rows=None):
        for i in rows or self.selected_rows():
            self.clips[i].options.update(values)
        self.changed()
        self.reselect()

    def change_speed(self):
        speed, ok = QInputDialog.getDouble(
            self, 'Playback speed', 'Export speed for selected cuts', 1.0, 0.1, 4.0, 3
        )
        if ok:
            self.bulk_options({'speed': f'{speed:g}', 'speed_keys': 'auto'})

    def change_maps(self):
        stem = self.ask_map(len(self.selected_rows()))
        if stem:
            for i in self.selected_rows():
                self.clips[i].map = stem
            self.changed()
            self.reselect()

    def play_all(self):
        if self.playlist_playing:
            self.pause()
            return
        self.stop_review()
        self.next_enabled(-1)

    def next_enabled(self, after):
        rows = [i for i, c in enumerate(self.clips) if c.enabled]
        i = next((n for n in rows if n > after), None)
        if i is None and rows and self.loop.isChecked():
            i = rows[0]
        if i is None:
            self.pause()
            if not rows:
                self.message('Enable one or more cuts first.')
            elif after >= 0 and self.rec and self.rec.valid:
                self.seek(self.rec.end)
                self.message('Reached the end of the playlist.')
            return
        self.search.clear()
        self.queue.setCurrentRow(i)
        if not self.rec or not self.rec.valid:
            self.pause()
            self.fail(f'Cannot play clip {i + 1}. Repair or disable it to continue.')
            return
        self.seek(self.rec.start)
        self.playlist_playing = True
        if (
            self.live_wanted
            and not self.manual_offline
            and self.setup_done
            and self.clip.map
            and not self.demo
            and not self.rendering
            and not self.batch_active
        ):
            # Do not burn through a short cut while CS:S loads its next map.
            self.wait_for_live = True
            self.play_btn.setText('Ⅱ  Pause')
            self.message('Waiting for the first live frame of clip ' + str(i + 1) + '…')
            if not self.job or self.job.cancel.is_set():
                self.schedule_live()
            return
        self.play()
