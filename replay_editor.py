"""Native desktop TrickSurf editor. Run Edit-Replays.exe from the Windows release."""
from copy import deepcopy
from pathlib import Path
import math
from threading import Event
import sys
import time

from PySide6.QtCore import Qt, QTimer, QUrl, QEvent
from PySide6.QtGui import QColor, QDesktopServices, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QCompleter,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QSplitter,
    QMessageBox,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
    QTabWidget,
    QSizePolicy,
)

import editor_core as core
from editor_core import ROOT, DOWNLOADS, CATALOG, Library, Recording, read_playlist, suggested_map
from editor_scene import load_scene
from editor_widgets import Browser, THEMES, Timeline, Viewport, Worker, button, label, row

from editor_engine import profile, frame_tick
import editor_config as config
from editor_workspace import Workspace
from editor_playlist import Playlist
from editor_project import publish_copy
from editor_production import Production
from editor_creative import design, keyframes, Curves
from editor_session import Sessions
from editor_pages import navigation, open_guide, read_preferences

STYLE = """
QWidget {background:#101721; color:#eef4fa; font-size:14px; font-family:"Segoe UI", "DejaVu Sans", Arial;}
QLabel {background:transparent;}
QTableView {alternate-background-color:#111d2a;}
QTableView::item {padding:2px 4px;}
QTableView::item:hover {background:#1b3345;}
QMenu {border:1px solid #354b60; padding:4px;}
QMenu::item {padding:7px 22px;}
QMenu::item:selected {background:#215069;}
QSplitter::handle {background:#304253;border-radius:2px;}
QSplitter::handle:hover {background:#91e4ff;}
QPushButton#compact {padding:3px 7px;font-size:13px;}
QPushButton#compact:checked {color:#91e4ff;}
QLabel#brand {font-size:21px; font-weight:bold; color:#91e4ff;}
QLabel#heading {font-size:17px; font-weight:600;}
QLabel#muted {color:#a6b9c9; font-size:13px;}
QLabel#ice {color:#91e4ff; font-size:14px; font-weight:600;}
QLabel#error {color:#ffac96; font-size:13px;}
QPushButton,QLineEdit,QComboBox,QSpinBox {background:#1c2937;border:1px solid #324457;
 border-radius:6px; padding:7px 10px; min-height:17px;}
QPushButton {font-weight:500;}
QPushButton:hover,QLineEdit:focus,QComboBox:focus,QSpinBox:focus {border-color:#91e4ff;}
QPushButton:disabled {color:#647383;}
QPushButton#primary {background:#91e4ff;color:#0c2333;font-weight:650;}
QPushButton#primary:hover {background:#bbf0ff;}
QPushButton#primary:disabled {background:#354455;color:#738393;}
QPushButton#theme {padding:5px 2px;font-size:13px;}
QPushButton:checked {background:#244956;border-color:#91e4ff;}
QLineEdit,QComboBox,QSpinBox,QListWidget,QTableView {background:#0d151f;selection-background-color:#225065;}
QLineEdit,QSpinBox {padding:6px 8px;}
QListWidget,QTableView {border:1px solid #2c3c4c;border-radius:6px;outline:none;gridline-color:#273746;}
QListWidget::item {padding:7px 9px;}
QListWidget::item:selected,QTableView::item:selected {background:#224555;color:#b6efff;}
QListWidget::item:hover {background:#192e3f;}
QHeaderView::section {background:#1c2937;color:#a9bbcd;border:0;padding:6px;}
QScrollArea {border:0;}
QScrollBar:vertical {width:10px;background:#101721;}
QScrollBar::handle:vertical {background:#35495a;min-height:18px;border-radius:4px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QFrame#rail {background:#0b1119; border-right:1px solid #283442;}
QFrame#card {background:#151f2b; border:1px solid #2b3848; border-radius:12px;}
QPushButton#nav {background:transparent; color:#a9baca; text-align:left; padding:11px 14px;border:none; border-radius:7px;}
QPushButton#nav:checked {background:#193641; color:#94e9ff; font-weight:650;}
QPushButton#nav:hover {background:#203140;}
QPushButton#guide {color:#91e4ff; font-size:13px; padding:8px 4px;}
QLabel#title {font-size:23px; font-weight:650; letter-spacing:-0.5px;}
QLabel#hero {font-size:39px; font-weight:700; letter-spacing:-1px;}
QLabel#eyebrow {font-weight:600; color:#77cee9; font-size:11px; letter-spacing:1px;}
QLabel#caption {font-size:14px; color:#d4e2ee;}
QListWidget#recents {background:transparent; border:none;}
QListWidget#recents::item {border-bottom:1px solid #273645; padding:13px 6px;}
QTabWidget::pane {border:0; background:#101721;}
QTabBar::tab {padding:9px 14px; margin-right:4px; color:#a6b9c9; border-bottom:2px solid #283949;}
QTabBar::tab:selected {color:#94e9ff; border-bottom:2px solid #91e4ff; font-weight:650;}
QProgressBar {border:0;background:#304253;border-radius:3px;}
QProgressBar::chunk {background:#91e4ff;border-radius:3px;}
QDoubleSpinBox {background:#0d151f; border:1px solid #324457;border-radius:6px;padding:7px;}
QComboBox:disabled,QSpinBox:disabled,QDoubleSpinBox:disabled,QLabel#caption:disabled,QCheckBox:disabled {color:#78899b;}
QComboBox:disabled,QSpinBox:disabled,QDoubleSpinBox:disabled {background:#131d28;border-color:#263645;}
QCheckBox {background:transparent;}
QCheckBox::indicator:unchecked {width:12px; height:12px; background:#0d151f; border:1px solid #5c7284; border-radius:3px;}
QCheckBox::indicator:hover {border:1px solid #91e4ff;}
QTableView::item {padding-left:7px;}
QHeaderView::section {padding:9px;}
QToolTip {background:#183448;color:white;border:1px solid #517c91;padding:5px;}
"""
RANGES = {'start':'First tick', 'end':'Last tick', 'speed':'Speed  ×', 'fov':'Field of view  °',
          'smooth':'Look smoothing  %', 'range':'Default range', 'hold_in_ms':'Hold first  ·  ms',
          'hold_out_ms':'Hold last  ·  ms', 'fade_in_ms':'Fade in  ·  ms', 'fade_out_ms':'Fade out  ·  ms'}
CREDITS = {'hud_theme':'Theme', 'accent':'Accent', 'title':'Trick title', 'player':'Surfer',
           'title_enabled':'Show credit', 'velo_enabled':'Show speed', 'input_enabled':'Show keys'}
TOGGLE = {'1':'Show', '0':'Hide'}
CHOICES = {'range':{'timed':'Timed','full':'Full'}, 'hud_theme':{t:t.title() for t in THEMES},
           'title_enabled':TOGGLE, 'velo_enabled':TOGGLE, 'input_enabled':TOGGLE}


class Editor(Production, Workspace, Playlist, Sessions, QWidget):
    design = design
    keyframes = keyframes

    def __init__(self, startup_file=None):
        super().__init__()
        self.setWindowTitle('SVR  /  TrickSurf replay editor')
        self.resize(1390, 900)
        self.ini_defaults, self.ini_warnings = config.installed_options(core.RUNTIME)
        self.options, self.recents = read_preferences(self.ini_defaults)
        self.draft_label = 'Map sketch'
        self.profile = {k: str(v) for k, v in profile(self.options).items()}
        self.library = Library()
        self.accent = THEMES['glacier']
        QApplication.instance().installEventFilter(self)
        self.clips, self.tail = [], []
        self.fields, self.themes = {}, {}
        self.index, self.tick = 0, 0
        self.clip = self.rec = self.scene_key = None
        self.dirty = self.rendering = False
        self.closing = False
        self.demo = True
        self.loading = 0
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.advance)
        self.change_timer = QTimer(self)
        self.change_timer.setSingleShot(True)
        self.change_timer.timeout.connect(self.apply)
        self.folder = ROOT
        self.viewer = None
        self.copy_cancel = None
        self.workspace = QWidget()
        self.init_workspace()
        self.init_production()
        self.render_clip = button('Render clip', lambda: self.export(False))
        self.render_all = button('Render playlist', lambda: self.export(True), True)
        body = QHBoxLayout(self.workspace)
        body.setContentsMargins(0,0,0,0)
        body.setSpacing(20)
        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setHandleWidth(6)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setOpaqueResize(False)
        body.addWidget(self.splitter, 1)
        preview = QWidget()
        self.splitter.addWidget(preview)
        left = self.preview_box = QVBoxLayout(preview)
        left.setContentsMargins(0, 0, 0, 2)
        left.setSpacing(5)
        self.scene_label = label('', 'muted')
        self.scene_label.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.map_toggle = button('Overhead', self.toggle_map)
        self.map_toggle.setCheckable(True)
        self.live_btn = button('Live CS:S',self.live,True,'Connect the real game camera to the timeline')
        self.final_btn = button('Final preview',self.final_preview,False,'Render the cut and inspect the encoded frames')
        self.fades = QCheckBox('Fades')
        self.fades.setChecked(True)
        self.fades.setToolTip('Show SVR fades in the live view. Uncheck to see through black endpoints while trimming.')
        self.fades.toggled.connect(lambda: self.send_pose() if self.job and self.job.live else None)
        self.fades.hide()
        self.inspector_btn = button('Inspector', lambda checked: self.inspector_panel.setVisible(checked))
        self.inspector_btn.setCheckable(True)
        self.inspector_btn.setChecked(True)
        preview_tools = row(
            self.live_btn,
            self.final_btn,
            self.scene_label,
            self.fades,
            self.map_toggle,
            button('Full screen', self.fullscreen, hint='F11 · Esc to exit'),
            self.inspector_btn,
        )
        preview_tools.setStretch(2,1)
        left.addLayout(preview_tools)
        self.view = Viewport(self.profile)
        self.view.clicked.connect(self.play)
        left.addWidget(self.view, 5)
        self.position = QSpinBox()
        self.position.setPrefix('Tick  ')
        self.position.valueChanged.connect(self.seek)
        self.output_position = QSpinBox()
        self.output_position.setPrefix('Frame  ')
        self.output_position.setToolTip('Exact encoded frame, including holds and fades')
        self.output_position.valueChanged.connect(self.seek_frame)
        self.output_position.hide()
        self.clock = label('', 'ice')
        self.cut = label('', 'muted')
        self.timeline = Timeline()
        self.timeline.seek.connect(self.scrub)
        self.timeline.marker.connect(self.add_marker)
        self.timeline.trim.connect(lambda key, t: self.option(key, t))
        self.snap = QCheckBox('Snap')
        self.snap.setToolTip('Snap to markers, timed endpoints, button and hull changes')
        self.snap.toggled.connect(lambda checked: setattr(self.timeline, 'snap', checked))

        def small(text, slot, hint=''):
            b = button(text, slot, hint=hint)
            b.setObjectName('compact')
            return b

        self.cut.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        ruler = row(
            self.position,
            self.output_position,
            self.clock,
            self.cut,
            self.snap,
            small('Fit', self.timeline.fit, 'Fit recording'),
            small('Zoom to cut', self.timeline.zoom_cut),
            small('+ Mark', self.add_marker, 'M · Add or edit a named marker'),
            small('Go to', self.marker_list),
        )
        ruler.setStretch(3, 1)
        left.addLayout(ruler)
        left.addWidget(self.timeline)
        self.play_btn = button('▶  Play', self.play, True, 'Space · Play or pause the selected cut')
        self.play_btn.setMinimumWidth(94)
        self.loop = QCheckBox('Loop')
        self.loop.setChecked(self.options["loop"])
        self.preview_speed = QComboBox()
        self.preview_speed.setToolTip('Preview only. Export timing is unchanged.')
        for v in (0.25, 0.5, 1.0, 1.5, 2.0):
            self.preview_speed.addItem(f'{v:g}×', v)
        self.preview_speed.setCurrentIndex(2)
        self.preview_speed.activated.connect(self.rate_changed)
        left.addLayout(
            row(
                self.play_btn,
                button('−1', lambda: self.seek(int(self.tick) - 1), hint='Left arrow'),
                button('+1', lambda: self.seek(int(self.tick) + 1), hint='Right arrow'),
                self.preview_speed,
                self.loop,
                None,
                button('Set in   I', lambda: self.mark('start')),
                button('Set out   O', lambda: self.mark('end')),
                button('Timed', lambda: self.range('timed')),
                button('Full', lambda: self.range('full')),
            )
        )
        self.splitter.addWidget(self.playlist_panel())
        self.splitter.setSizes([475, 270])
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 1)
        scroll = self.inspector_panel = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(340)
        panel = QWidget()
        scroll.setWidget(panel)
        body.addWidget(scroll)
        right = QVBoxLayout(panel)
        right.setContentsMargins(0,0,12,0)
        right.setSpacing(10)
        self.clip_title = label('Clip', 'heading')
        right.addLayout(row(self.clip_title, None, button('Clear overrides', self.reset)))
        self.path = label('', 'muted')
        self.path.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        right.addLayout(row(self.path,button('Replace', lambda: self.add_file(True))))
        self.map = QLineEdit()
        self.map.setPlaceholderText('Map name without .bsp')
        names = sorted({'de_dust2', 'de_train', *(entry['bsp'] for entry in CATALOG.values())})
        suggestions = QCompleter(names, self.map)
        suggestions.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        suggestions.setFilterMode(Qt.MatchFlag.MatchContains)
        self.map.setCompleter(suggestions)
        self.map.textEdited.connect(self.edited)
        suggestions.activated.connect(lambda name: self.choose_map(name))
        right.addLayout(row(label('BSP', 'muted'), self.map))
        self.metadata = label('', 'muted')
        right.addWidget(self.metadata)
        self.inspector = QTabWidget()
        right.addWidget(self.inspector)
        def tab(name):
            widget = QWidget()
            self.inspector.addTab(widget,name)
            layout = QVBoxLayout(widget)
            layout.setContentsMargins(0,14,0,6)
            layout.setSpacing(12)
            return layout
        playback = tab('Playback')
        playback.addLayout(self.grid(RANGES))
        self.curves_btn = button('Camera, speed && freezes…', self.keyframes)
        playback.addWidget(self.curves_btn)
        playback.addStretch()
        appearance = tab('Theme && HUD')
        swatches = QHBoxLayout()
        for key, color in THEMES.items():
            b = button(key.title(), lambda checked=False, k=key: self.option('hud_theme', k))
            b.setObjectName('theme')
            b.setCheckable(True)
            b.setStyleSheet(f'color:{color}; border-bottom:3px solid {color};')
            self.themes[key] = b
            swatches.addWidget(b)
        appearance.addLayout(swatches)
        appearance.addLayout(self.grid(CREDITS))
        appearance.addWidget(button('Design HUD && presets…', self.design))
        appearance.addStretch()
        right.addLayout(row(button('Import .ini', self.load_ini), button('Export overrides…', self.save_ini)))
        right.addWidget(button('Update file defaults…', self.update_defaults))
        help_text = label('Blank fields inherit file settings. Enter auto to use the movie default. Both cut ticks are included.', 'muted')
        help_text.setWordWrap(True)
        right.addWidget(help_text)
        right.addStretch()
        self.status = label('Ready', 'muted')
        self.status.setWordWrap(True)
        self.open_movie = button('Open movie', self.show_movie)
        self.open_movie.hide()
        root = navigation(self)
        self.session_controls(root)
        root.addLayout(row(self.status, self.open_movie))
        self.clips = read_playlist(ROOT/'examples/playlist.txt')[0][:1]
        self.reset_history()
        self.rebuild(0)
        self.page(0)
        opened = startup_file and self.load(startup_file)
        if not self.setup_done:
            error = self.status.text() if startup_file and not opened else ''
            self.page(6)
            if error:
                self.fail(error)
            elif opened:
                self.message(f'Loaded {Path(startup_file).name}. Choose how to start editing.')

    def grid(self, fields):
        grid = QGridLayout()
        grid.setSpacing(7)
        for i, (key, title) in enumerate(fields.items()):
            y, x = i//2*2, i%2
            grid.addWidget(label(title, 'muted'), y, x)
            if key in CHOICES:
                w = QComboBox()
                for value, name in {'':'Inherit', **CHOICES[key], 'auto':'Auto'}.items():
                    w.addItem(name, value)
                w.activated.connect(self.edited)
            else:
                w = QLineEdit()
                w.setPlaceholderText('Inherit')
                w.textEdited.connect(self.edited)
                w.returnPressed.connect(lambda: self.view.setFocus())
            self.fields[key] = w
            if key == 'accent':
                self.swatch = button('', self.color)
                self.swatch.setFixedWidth(32)
                grid.addLayout(row(w, self.swatch), y+1, x)
            else:
                grid.addWidget(w, y+1, x)
        grid.setColumnStretch(0,1)
        grid.setColumnStretch(1,1)
        return grid

    def fail(self, text):
        self.status.setText(str(text))
        self.status.setStyleSheet('color:#ffac96;')

    def message(self, text):
        self.status.setStyleSheet('')
        self.status.setText(text)

    def choose_map(self, name):
        self.map.setText(name)
        self.edited()
        self.apply()

    def set_field(self, key, value):
        w = self.fields[key]
        if isinstance(w, QComboBox):
            # Keep invalid draft values intact until this field is explicitly fixed.
            if w.count() > len(CHOICES[key]) + 2:
                w.removeItem(w.count() - 1)
            if w.findData(value) < 0:
                w.addItem('Invalid · ' + str(value), value)
            w.setCurrentIndex(w.findData(value))
        else:
            w.setText(str(value))

    def edited(self):
        if not self.clip:
            return
        self.pause()
        self.clip.map = self.map.text().strip()
        for key, w in self.fields.items():
            value = w.currentData() if isinstance(w, QComboBox) else w.text().strip()
            if value:
                self.clip.options[key] = value
            else:
                self.clip.options.pop(key, None)
        self.changed((self.index, self.sender()) if isinstance(self.sender(), QLineEdit) else None)
        self.change_timer.start(180)

    def option(self, key, value):
        self.set_field(key, value)
        self.edited()
        self.apply()

    def color(self):
        color = QColorDialog.getColor(QColor(self.accent), self, 'Accent and pressed key color')
        if color.isValid():
            self.option('accent', color.name().upper())

    def mark(self, key):
        if self.change_timer.isActive():
            self.apply()
        if not self.rec:
            return
        t = int(self.tick)
        if key == 'start' and t > self.rec.end:
            self.set_field('end', t)
        if key == 'end' and t < self.rec.start:
            self.set_field('start', t)
        self.option(key, t)

    def range(self, mode):
        self.set_field('start', 'auto')
        self.set_field('end', 'auto')
        self.option('range', mode)
        if self.rec:
            self.seek(self.rec.start)

    def reset(self):
        self.clip.options.clear()
        self.changed()
        self.reselect()

    def select(self, i):
        if i < 0:
            return
        self.pause()
        self.index = i
        self.clip = self.clips[i]
        self.clip_title.setText(f'Clip {i+1:02d}')
        self.path.setText(self.path.fontMetrics().elidedText(self.clip.file.name, Qt.TextElideMode.ElideMiddle, 211))
        self.path.setToolTip(str(self.clip.file))
        self.map.setText(self.clip.map)
        self.map.setCursorPosition(0)
        for key in self.fields:
            self.set_field(key, self.clip.options.get(key,''))
        if not self.demo and not self.manual_offline and self.setup_done:
            self.live_wanted = self.live_wanted or self.options['auto_live']
        self.apply(True)
        if not self.demo and self.live_wanted and not self.decoder:
            self.schedule_live()

    def apply(self, rewind=False):
        self.change_timer.stop()
        self.pause()
        if self.decoder and not self.proof_current():
            self.stop_review()
            self.scene_label.setText(self.draft_label)
        if self.job and self.job.live and self.clip.map != self.job.clips[0].map:
            self.pending_live = self.live_wanted
            self.stop_job()
            self.view.picture = None
        if not self.rendering:
            self.message('Drag to scrub   ·   Space to play   ·   ← / → step one tick   ·   I / O set the cut')
        try:
            unknown = self.clip.options.keys() - self.fields.keys() - {'hud_layout', 'camera', *Curves.TYPES}
            if unknown:
                raise ValueError('Unknown option: '+', '.join(unknown))
            self.rec = Recording(self.clip)
        except (ValueError, OSError) as error:
            self.rec = None
            self.fail(error)
        rec = self.rec
        data = rec.graph() if rec else []
        self.view.set_data(rec, data)
        self.timeline.set_data(rec, data, self.clip.file, self.clip.markers)
        self.play_btn.setEnabled(bool(rec and rec.valid))
        self.position.setEnabled(bool(rec))
        self.describe(self.index)
        for k in ('speed', 'fov'):
            self.fields[k].setEnabled(True)
            self.fields[k].setToolTip('')
        self.curves_btn.setText('Camera, speed && freezes…')
        if not rec:
            self.metadata.setText('Check this file and its settings.')
            self.cut.clear()
            self.clock.clear()
            return
        info = rec.info
        active = sum(
            bool(info[k])
            for k in Curves.TYPES
            if not k.startswith('camera_') or info['camera'] == 'cinematic'
        )
        if active:
            self.curves_btn.setText(f'Camera, speed && freezes…  ({active})')
        for k in ('speed', 'fov'):
            if info[k + '_keys']:
                self.fields[k].setEnabled(False)
                self.fields[k].setToolTip(
                    'This value follows keyframes. Clear that track in Camera, speed & freezes to edit a constant value.'
                )
        theme = info['hud_theme'] or self.profile.get('hud_theme', 'glacier')
        self.accent = THEMES.get(theme, THEMES['glacier']) if info['accent'] < 0 else f"#{info['accent']:06X}"
        self.swatch.setStyleSheet(f'background:{self.accent};')
        for name, btn in self.themes.items():
            btn.setChecked(theme == name)
        self.metadata.setText(f"Source  0–{rec.count-1}    ·    Timed  {info['timed_start']}–{info['timed_end']}    ·    100 Hz")
        self.cut.setText(
            f'{rec.start} – {rec.end}   ·   {rec.duration_ms / 1000:.3f} s' if rec.valid else 'Invalid cut'
        )
        self.cut.setToolTip(self.cut.text())
        if not rec.valid:
            self.fail('Choose ordered ticks within the source recording or click Full to reset the cut.')
        for key in self.fields.keys() - CHOICES.keys():
            value = info[key]
            if key.startswith('fade') and value == -1:
                value = self.profile.get('playlist_fade_ms', '240')
            if key == 'fov' and not value:
                value = 'Game'
            if key == 'accent':
                value = self.accent
            if key in ('speed', 'fov') and info[key + '_keys']:
                value = 'Keyframed'
            self.fields[key].setPlaceholderText(str(value) or 'From record')
        self.position.blockSignals(True)
        self.position.setRange(0, rec.count-1)
        self.position.blockSignals(False)
        start = rec.start
        if rewind and self.live_wanted and rec.valid and self.fades.isChecked() and not self.decoder:
            # Start on a visible frame even when the opening sample is black.
            ms = info['fade_in_ms'] if info['fade_in_ms'] >= 0 else self.options['fade']
            clear_at = min(ms,rec.duration_ms/4)
            start = min(rec.end, math.ceil(rec.at_ms(clear_at)))
        self.seek(start if rewind else int(self.tick))
        self.opening_tick = start if rewind and start != rec.start else None
        if self.clip.map != self.scene_key:
            self.load_map(self.clip.map)
            if self.live_wanted:
                self.schedule_live()

    def load_map(self, stem):
        self.scene_key = stem
        self.view.scene = None
        if not self.job and not self.decoder:
            self.scene_label.setText('Loading BSP…')
        if not stem:
            self.draft_label = 'Choose a map'
            self.scene_label.setText(self.draft_label)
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
            if self.closing:
                return
            if self.scene_key and self.scene_key != stem:
                self.load_map(self.scene_key)
            elif self.scene_key == stem:
                self.view.scene = scene
                self.draft_label = 'Map sketch' if scene else 'Route only'
                if not self.job and not self.decoder:
                    self.scene_label.setText(self.draft_label)
                hint = ('Live CS:S includes the SVR compositor. Final preview also includes video compression.'
                        if scene else f'Install {stem}.bsp in CS:S for a 3D preview. You can still scrub the route.')
                self.scene_label.setToolTip(error or hint)
                if error:
                    self.fail(error)
                self.view.update()
        Worker(self, sketch, complete, self.message, lambda err: complete(error=err)).start()

    def toggle_map(self, checked):
        self.view.overhead = checked
        self.view.update()

    def scrub(self, tick):
        self.view.setFocus()
        self.seek(tick)

    def seek(self, tick):
        self.opening_tick = None
        self.pause()
        if self.rec:
            self.display(max(0, min(tick, self.rec.count-1)))

    def display(self, tick, fade=0, milliseconds=None):
        if self.decoder and self.rec.valid and self.rec.start <= tick <= self.rec.end:
            if milliseconds is None:
                milliseconds = self.rec.time_at(tick)
            tick = frame_tick(
                self.rec, math.floor(milliseconds * self.options['fps'] / 1000 + 1e-8), self.options
            )
        self.tick = self.view.tick = tick
        self.view.fade = fade
        self.view.pose = self.rec.sample(tick, self.timer.isActive())
        self.send_pose(milliseconds)
        self.view.update()
        self.position.blockSignals(True)
        self.position.setValue(int(tick))
        self.position.blockSignals(False)
        self.clock.setText(f'{int(tick)//6000:02d}:{int(tick)//100%60:02d}.{int(tick)%100:02d}')
        self.timeline.show_tick(tick)

    def rate_changed(self):
        if self.timer.isActive():
            now = time.monotonic()
            self.started = now - (now - self.started) * self.play_rate / self.preview_speed.currentData()
        self.play_rate = self.preview_speed.currentData()

    def pause(self):
        self.wait_for_live = False
        self.playlist_playing = False
        self.timer.stop()
        self.play_btn.setText('▶  Play')
        self.view.fade = 0
        self.view.update()

    def play(self):
        if self.wait_for_live or self.timer.isActive():
            self.pause()
            return
        if self.change_timer.isActive():
            self.apply()
        rec = self.rec
        if not rec or not rec.valid:
            return
        offset = 0
        if self.decoder and self.output_position.value() < self.output_position.maximum():
            offset = self.output_position.value()*1000/self.options['fps']
        elif self.opening_tick is None and rec.start < self.tick < rec.end:
            offset = rec.time_at(self.tick)
        self.opening_tick = None
        self.play_rate = self.preview_speed.currentData()
        self.started = time.monotonic() - offset / (1000 * self.play_rate)
        self.play_btn.setText('Ⅱ  Pause')
        self.timer.start()
        self.advance()

    def advance(self):
        rec = self.rec
        elapsed = (time.monotonic() - self.started) * 1000 * self.play_rate
        if elapsed >= rec.duration_ms:
            if self.playlist_playing:
                self.next_enabled(self.index)
                return
            if not self.loop.isChecked():
                if self.decoder:
                    self.seek_frame(self.output_position.maximum())
                else:
                    self.seek(rec.end)
                return
            elapsed %= rec.duration_ms
        fade = 0
        for key, distance in [('fade_in_ms', elapsed), ('fade_out_ms', rec.duration_ms-elapsed)]:
            length = rec.info[key]
            if length < 0:
                length = int(self.profile.get('playlist_fade_ms', 240))
            if length:
                fade = max(fade, 1-distance/min(length, rec.duration_ms/4))
        self.display(rec.at_ms(elapsed), fade, elapsed)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress and self.isActiveWindow() and self.pages.currentIndex()==1 and not event.modifiers() & (
                Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ControlModifier):
            focus = QApplication.focusWidget()
            if not isinstance(focus, (QLineEdit, QComboBox)) and event.key() in (
                Qt.Key.Key_Left,
                Qt.Key.Key_Right,
                Qt.Key.Key_I,
                Qt.Key.Key_O,
                Qt.Key.Key_M,
                Qt.Key.Key_Space,
            ):
                self.keyPressEvent(event)
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        if self.pages.currentIndex()!=1:
            return super().keyPressEvent(event)
        k = event.key()
        if k == Qt.Key.Key_M:
            self.add_marker()
        elif k == Qt.Key.Key_Space:
            self.play()
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            if self.decoder and QApplication.focusWidget()==self.output_position:
                self.output_position.stepBy(step if k==Qt.Key.Key_Right else -step)
            else:
                self.seek(int(self.tick)+(step if k == Qt.Key.Key_Right else -step))
        elif k in (Qt.Key.Key_I, Qt.Key.Key_O):
            self.mark('start' if k == Qt.Key.Key_I else 'end')
        else:
            super().keyPressEvent(event)

    def append_clips(self, clips, defaults=True):
        if defaults:
            for clip in clips:
                self.defaults_for(clip)
        self.page(1)
        if clips and suggested_map(clips[0].file):
            self.remember(clips[0].file)
        if not clips:
            return
        initial = self.demo
        if initial:
            self.clips, self.tail = [], []
            self.project = None
        first = len(self.clips)
        self.clips.extend(clips)
        if initial:
            self.demo = False
            self.reset_history(True)
            self.mark_dirty()
        else:
            self.changed()
        self.search.clear()
        self.rebuild(first)
        if self.rec and self.rec.valid:
            self.message(f'Added {len(clips)} replay(s). Press Play to preview the selected run.')

    def recent(self):
        self.pause()
        path = DOWNLOADS / 'editor.txt'
        if not path.is_file():
            path = DOWNLOADS / 'playlist.txt'
        if path.is_file():
            self.load(path, True)
        else:
            self.message('No recent batch. Browse TrickSurf or open an existing playlist.')

    def browse(self):
        self.pause()
        browser = Browser(self, self.library)
        QShortcut(Qt.Key.Key_F1, browser, lambda: open_guide(self, 'downloads'))
        if browser.exec():
            self.append_clips(browser.clips)
        browser.deleteLater()

    def export(self, all_clips):
        if self.rendering or self.batch_active:
            self.message('Use Batch to queue another render while this one runs.')
            return
        self.pause()
        if self.change_timer.isActive():
            self.apply()
        extension = config.suffix(self.options)
        movie = QFileDialog.getSaveFileName(
            self, 'Render a new movie', str(Path(self.options['folder'] or self.folder) / ('surf' + extension)),
            f'{config.codec_text(self.options)} (*{extension})', options=QFileDialog.Option.DontConfirmOverwrite,
        )[0]
        if not movie:
            return
        if not Path(movie).suffix:
            movie += extension
        if Path(movie).exists() or Path(movie).is_symlink() or Path(movie).suffix.lower() != extension:
            self.fail(f'Choose a new {extension} filename. Existing files are preserved.')
            return
        clips = deepcopy(self.clips if all_clips else [self.clip])
        if len(clips) == 1 and clips[0].enabled and self.proof_current():
            self.copy_movie(self.proof[1], Path(movie))
            return
        self.start_render(clips, Path(movie))

    def start_render(self, clips, movie):
        self.preflight(clips, movie)

    def copy_movie(self, source, destination):
        self.render_clip.setEnabled(False)
        self.render_all.setEnabled(False)
        self.message('Saving the reviewed movie…')
        self.rendering = True
        self.final_btn.setEnabled(False)
        self.live_btn.setEnabled(False)
        self.copy_cancel = cancel = Event()
        expected = self.proof[2] if self.proof and self.proof[1] == source else None
        self.progress_panel.show()
        self.phase.setText('Copying reviewed movie…')
        self.cancel.setEnabled(True)
        self.bar.setRange(0, 0)
        self.counter.clear()

        def copy(report):
            return publish_copy(source, destination, cancel, expected, report)

        def done(published, error=None):
            self.copy_cancel = None
            self.progress_panel.hide()
            self.rendering = False
            self.final_btn.setEnabled(True)
            self.live_btn.setEnabled(True)
            self.render_clip.setEnabled(True)
            self.render_all.setEnabled(True)
            if error:
                self.fail(error)
            elif not published:
                self.message('Export cancelled.')
            else:
                self.movie = destination
                self.open_movie.show()
                self.remember(destination)
                self.message('Saved '+str(destination))

        Worker(self, copy, done, self.phase.setText, lambda err: done(None, err)).start()

    def show_movie(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.movie)))

    def closeEvent(self, event):
        self.auto_timer.stop()
        self.pause()
        if self.job:
            if self.job.live or QMessageBox.question(self, 'Render in progress', 'Cancel the render and close the editor?')==QMessageBox.StandardButton.Yes:
                self.wait_close = True
                self.stop_batch()
                self.next_job = None
                self.stop_job()
            event.ignore()
        elif not self.closing and not self.discard():
            event.ignore()
        else:
            self.closing = True
            if self.copy_cancel:
                self.copy_cancel.set()
            self.stop_review()
            self.stop_batch()
            self.scan_timer.stop()
            if self.scan_cancel:
                self.scan_cancel.set()
            if self.downloads.indexing:
                self.downloads.indexing.set()
            if self.downloads.refreshing:
                self.downloads.refreshing.set()
            if self.preflight_dialog:
                self.preflight_dialog.cleanup()
            self.autosave_timer.stop()
            if self.viewer:
                self.viewer.close()
            if self.rendering or self.loading or any(w.isRunning() for w in self.findChildren(Worker)):
                self.message('Closing background tasks…')
                self.setEnabled(False)
                QTimer.singleShot(50, self.close)
                event.ignore()


def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    window = Editor(Path(sys.argv[1]) if len(sys.argv) == 2 else None)
    window.show()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
