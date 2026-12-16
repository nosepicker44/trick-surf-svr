"""SVR render controls. Project values never contain commands or paths to executables."""

from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import Qt, Signal, QRectF
from PySide6.QtGui import QColor, QIntValidator, QLinearGradient, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QCompleter,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QMessageBox,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from tricksurf import config, core
from tricksurf.engine import DEFAULTS, FPS, SAMPLES
from tricksurf.themes import THEMES
from tricksurf.ui.config_files import ConfigFiles
from tricksurf.ui.creative import paint_hud
from tricksurf.ui.widgets import ThemePicker, button, label, row


class HudExample(QWidget):
    """Offline illustration. The native compositor still owns live preview and capture."""

    def __init__(self):
        super().__init__()
        self.profile = {}
        self.setMinimumHeight(126)
        self.setMaximumHeight(210)
        self.setToolTip('Sample data. Use Live CS:S for the actual game image and fonts.')

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        gradient = QLinearGradient(0, 0, self.width(), self.height())
        gradient.setColorAt(0, QColor('#21415a'))
        gradient.setColorAt(1, QColor('#101d2d'))
        p.setPen(QPen(QColor('#2f495d'), 1))
        p.setBrush(gradient)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 10, 10)
        p.setPen(QPen(QColor('#663e697f'), 1, Qt.PenStyle.DashLine))
        for i in (1, 2):
            p.drawLine(i * self.width() // 3, 4, i * self.width() // 3, self.height() - 4)
            p.drawLine(4, i * self.height() // 3, self.width() - 4, i * self.height() // 3)
        if self.profile:
            pose = SimpleNamespace(velocity=(1230, 708, -271), buttons=8 | 512 | 2)
            info = dict(
                title='TrickSurf',
                player='Surfer',
                hud_theme='',
                accent=-1,
                title_enabled=-1,
                velo_enabled=-1,
                input_enabled=-1,
            )
            paint_hud(p, self.width(), self.height(), info, self.profile, pose)
        p.end()


class Exposure(QDoubleSpinBox):
    def textFromValue(self, value):
        # Keep full precision from imported profiles without a row of trailing zeroes.
        text = self.locale().toString(value, 'f', self.decimals())
        return text.rstrip('0').rstrip(self.locale().decimalPoint())


class Position(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.axes = []
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        for axis in ('X', 'Y'):
            spin = QSpinBox()
            spin.setRange(-100, 100)
            spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.PlusMinus)
            spin.setPrefix(axis + '   ')
            spin.valueChanged.connect(lambda: self.changed.emit())
            box.addWidget(spin, 1)
            self.axes.append(spin)
        self.setFocusProxy(self.axes[0])

    def setValue(self, value):
        for axis, n in zip(self.axes, config.vector(value)):
            axis.setValue(n)

    def value(self):
        return ' '.join(str(axis.value()) for axis in self.axes)


class ColorField(QWidget):
    changed = Signal()

    def __init__(self, theme=None):
        super().__init__()
        self.theme = theme
        self.edit = QLineEdit()
        self.setFocusProxy(self.edit)
        self.swatch = button('', self.pick, hint='Choose a color and opacity')
        self.swatch.setFixedSize(36, 33)
        box = row(self.swatch, self.edit)
        box.setContentsMargins(0, 0, 0, 0)
        if theme:
            auto = button('Auto', lambda: self.setValue('auto'), hint='Follow the theme of each clip')
            auto.setAccessibleName('Use the clip theme for pressed keys')
            box.addWidget(auto)
        self.setLayout(box)
        self.edit.textChanged.connect(self.update_swatch)
        self.edit.textChanged.connect(lambda: self.changed.emit())

    def color(self):
        if self.theme and self.edit.text().strip().lower() == 'auto':
            return QColor(THEMES[self.theme()])
        return QColor(*config.vector(self.edit.text(), True))

    def update_swatch(self):
        try:
            color = self.color()
            css = f'background:{color.name()}; border:1px solid #637789;'
        except ValueError:
            css = 'background:#151f2b; border:2px solid #ffac96;'
        self.swatch.setStyleSheet(css)

    def pick(self):
        try:
            color = self.color()
        except ValueError:
            color = QColor('white')
        color = QColorDialog.getColor(
            color, self, 'HUD color', QColorDialog.ColorDialogOption.ShowAlphaChannel
        )
        if color.isValid():
            self.setValue(' '.join(map(str, color.getRgb())))

    def setValue(self, value):
        self.edit.setText(value)

    def value(self):
        return ' '.join(self.edit.text().lower().split())


def description(text):
    w = label(text, 'muted')
    w.setWordWrap(True)
    return w


DISPLAY = {
    'video_encoder': {
        k: v + ('  /  MOV' if k == 'dnxhr' else '  /  MP4') for k, v in config.ENCODERS.items()
    },
    'video_dnxhr_profile': {
        'lb': 'LB  ·  Low bandwidth',
        'sq': 'SQ  ·  Standard quality',
        'hq': 'HQ  ·  High quality',
    },
    'velocity': {'xy': 'XY  ·  Horizontal', 'xyz': 'XYZ  ·  3D', 'z': 'Z  ·  Vertical'},
    'velo_font_style': {'extraitalic': 'Oblique'},
    'input_style': {'tricksurf': 'TrickSurf keypad', 'arrows': 'Arrows'},
    'velo_style': {'tricksurf': 'TrickSurf', 'classic': 'Classic digits'},
}
EDIT_CHOICES = {
    'fps': FPS,
    'samples': SAMPLES,
    'velo_font': ('Arial', 'Segoe UI', 'Verdana', 'Courier New', 'Tahoma'),
}
NAMES = dict(
    config.NATIVE,
    size='playlist_downsample  /  -w  -h',
    samples='motion_blur_enabled  /  motion_blur_fps_mult',
    hdr_percent='mat_force_tonemap_scale',
    audio_enabled='audio_enabled  /  audio_encoder=aac',
)


class SVRSettings(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.fields = {}
        self.labels = {}
        self.owners = {}
        self.examples = []
        self.loading = True
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)
        self.scope = description('')
        self.scope.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.notice = button('INI warnings', self.warnings)
        self.notice.setStyleSheet('color:#ffc078')
        self.search = QLineEdit()
        self.search.setPlaceholderText('Find a setting or INI key')
        self.search.setAccessibleName('Find a setting or INI key')
        self.search.setFixedWidth(218)
        self.search.setClearButtonEnabled(True)
        head = row(
            self.scope,
            self.notice,
            self.search,
            button('View profile…', self.preview_profile),
            button('INI && CFG files…', self.files, hint='Open local game, profile and movie command files'),
        )
        head.setStretch(0, 1)
        root.addLayout(head)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self.video()
        self.speed()
        self.keys()
        self.capture()
        self.setup_search()
        self.save_button = button('Save settings', self.save, True)
        self.save_button.setToolTip(
            'Ctrl+S   /   Apply to Studio. Installed INI and CFG files stay unchanged.'
        )
        root.addLayout(
            row(
                button(
                    'Restore TrickSurf defaults', self.reset,
                    hint='Load the installed TrickSurf profile and reset local capture preferences'
                ),
                button(
                    'Reload INIs',
                    self.reload_ini,
                    hint='Reread installed SVR profiles and discard unapplied profile changes',
                ),
                None,
                button('Import INI…', self.import_ini),
                button('Export INI…', self.export_ini),
                self.save_button,
            )
        )
        self.fill(window.workspace.options)
        self.describe_source()

    def describe_source(self):
        scope = 'Project settings' if self.window.workspace.project else 'Studio defaults'
        self.scope.setText(f'{scope}    /    TrickSurf profile')
        self.scope.setToolTip('SVR loads default.ini, then tricksurf.ini, then your saved settings.')
        self.notice.setVisible(bool(self.window.workspace.ini_warnings))
        self.notice.setToolTip('\n'.join(self.window.workspace.ini_warnings))

    def warnings(self):
        QMessageBox.warning(self, 'SVR configuration', '\n'.join(self.window.workspace.ini_warnings))

    def setup_search(self):
        self.index = {}
        for key, field in self.labels.items():
            aliases = NAMES.get(key, '').split('  /  ')
            for alias in aliases:
                caption = field.text()
                if alias:
                    caption += '   ·   ' + alias
                self.index[caption] = key
        self.index['Lag compensation   ·   lagcomp_override'] = None
        complete = QCompleter(list(self.index), self.search)
        complete.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        complete.setFilterMode(Qt.MatchFlag.MatchContains)
        self.search.setCompleter(complete)
        complete.activated.connect(self.jump)
        self.search.returnPressed.connect(self.jump)
        shortcut = QShortcut('Ctrl+F', self, self.search.setFocus)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)

    def jump(self, text=None):
        query = (text or self.search.text()).strip().casefold()
        if not query:
            return
        for caption, key in self.index.items():
            if query in caption.casefold():
                self.search.clear()
                if key is None:
                    self.open_file(config.BASE_PROFILE, find='lagcomp_override=')
                    return
                area = self.owners[key]
                self.tabs.setCurrentWidget(area)
                control = self.fields[key]
                area.ensureWidgetVisible(control)
                if control.isEnabled():
                    control.setFocus()
                self.window.message(
                    f'{caption}   /   {control.toolTip().splitlines()[-1]}' if control.toolTip() else caption
                )
                return
        self.window.fail('No matching setting. Use INI & CFG files to search individual files.')

    def example(self, column):
        widget = HudExample()
        self.examples.append(widget)
        column.addWidget(label('HUD sketch    /    Sample inputs', 'muted'))
        column.addWidget(widget)

    def columns(self, title):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page = QWidget()
        area.setWidget(page)
        self.tabs.addTab(area, title)
        box = QHBoxLayout(page)
        box.setContentsMargins(0, 10, 4, 0)
        box.setSpacing(12)
        cols = []
        for _ in range(2):
            column = QVBoxLayout()
            column.setSpacing(12)
            column.setAlignment(Qt.AlignmentFlag.AlignTop)
            box.addLayout(column, 1)
            cols.append(column)
        return cols

    def group(self, column, title, hint, fields):
        card = QFrame()
        card.setObjectName('card')
        box = QVBoxLayout(card)
        box.setContentsMargins(17, 14, 17, 15)
        box.setSpacing(10)
        box.addWidget(label(title, 'heading'))
        if hint:
            box.addWidget(description(hint))
        grid = QGridLayout()
        grid.setHorizontalSpacing(15)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        for i, (key, caption, help_text) in enumerate(fields):
            control = self.control(key)
            name = label(caption, 'caption')
            name.setBuddy(control)
            tip = '\n'.join(part for part in (NAMES.get(key), help_text) if part)
            control.setToolTip(tip)
            control.setAccessibleName(caption)
            if isinstance(control, Position):
                for spin, axis in zip(control.axes, ('X', 'Y')):
                    spin.setAccessibleName(f'{title} {caption} {axis}')
            elif isinstance(control, ColorField):
                control.edit.setAccessibleName(caption)
                control.swatch.setAccessibleName(f'Choose color and opacity for {caption}')
            elif isinstance(control, QComboBox) and control.isEditable():
                control.lineEdit().setAccessibleName(caption)
            name.setToolTip(tip)
            grid.addWidget(name, i, 0)
            if key == 'folder':
                grid.addLayout(row(control, button('Browse', self.pick_folder)), i, 1)
            else:
                grid.addWidget(control, i, 1)
            self.fields[key] = control
            self.labels[key] = name
            self.owners[key] = self.tabs.widget(self.tabs.count() - 1)
        box.addLayout(grid)
        column.addWidget(card)
        return box

    def control(self, key):
        if key == 'theme':
            control = ThemePicker()
            signal = control.activated
        elif key in config.ALIGNMENTS:
            control = Position()
            signal = control.changed
        elif key in config.COLORS:
            theme = (lambda: self.fields['theme'].currentData()) if key == 'input_active_color' else None
            control = ColorField(theme)
            signal = control.changed
        elif key == 'folder':
            control = QLineEdit()
            control.setPlaceholderText('Ask each time')
            signal = control.textChanged
        elif key in EDIT_CHOICES or key in config.CHOICES:
            control = QComboBox()
            if key in EDIT_CHOICES:
                control.setEditable(True)
                control.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
                control.addItems([str(n) for n in EDIT_CHOICES[key]])
                if key != 'velo_font':
                    control.setValidator(QIntValidator(*config.LIMITS[key], control))
            else:
                for v in config.CHOICES[key]:
                    fallback = v if key in ('size', 'preset') else v.title()
                    control.addItem(DISPLAY.get(key, {}).get(v, fallback), v)
            signal = control.currentTextChanged
        elif type(DEFAULTS[key]) is bool:
            control = QCheckBox('Enabled')
            signal = control.toggled
        else:
            if key == 'exposure':
                control = Exposure()
                control.setDecimals(9)
                control.setSingleStep(0.01)
            else:
                control = QSpinBox()
            control.setRange(*config.LIMITS[key])
            control.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.PlusMinus)
            if key == 'hdr_percent':
                control.setSpecialValueText('Auto')
                control.setSingleStep(5)
            if key == 'velo_fps':
                control.setSpecialValueText('Match movie FPS')
            if key in ('fade', 'velo_border_size', 'velo_shadow_offset'):
                control.setSpecialValueText('Off')
            signal = control.valueChanged
        signal.connect(self.changed)
        return control

    def video(self):
        left, right = self.columns('Video && audio')
        self.group(
            left,
            'Movie output',
            'Choose a codec and container for previews and exports.',
            [
                ('video_encoder', 'Encoder', 'H.264 for MP4 or DNxHR for MOV.'),
                ('size', 'Resolution', 'Supersampling renders at 1440p and resolves to 1080p.'),
                ('fps', 'Frame rate', 'Select or enter 1–1000 frames per second.'),
                ('crf', 'Quality · CRF', 'Lower numbers preserve more detail and produce larger files.'),
                ('preset', 'x264 preset', 'Slower presets spend more time compressing each frame.'),
                (
                    'video_x264_intra',
                    'All keyframes',
                    'Every frame is independently decodable. Increases file size.',
                ),
                ('video_dnxhr_profile', 'DNxHR profile', 'Select a DNxHR quality tier.'),
            ],
        )
        self.group(
            right,
            'Motion & transitions',
            'One sample turns blur off. Supersampling needs at least two.',
            [
                ('samples', 'Samples per frame', 'Select or enter 1–32 samples per output frame.'),
                (
                    'exposure',
                    'Exposure',
                    'Fraction of the frame interval sampled for motion blur, from 0 to 1.',
                ),
                ('fade', 'Fade · ms', 'Default fade at both ends. A cut can override each fade.'),
            ],
        )
        self.group(
            right,
            'Game sound',
            'Capture audio from CS:S during export. Replay files contain movement and inputs only.',
            [
                (
                    'audio_enabled',
                    'AAC stereo',
                    'Allows game sound during movie capture. Live inspection stays silent.',
                ),
            ],
        )
        self.summary = description('')
        right.addWidget(self.summary)

    def speed(self):
        left, right = self.columns('Speed HUD')
        self.group(
            left,
            'Speed display',
            'Position runs from −100 at the left or top to 100 at the right or bottom.',
            [
                ('show_speed', 'Show speed', 'A cut may override visibility.'),
                ('velo_style', 'Style', 'Choose the decorated readout or classic digits.'),
                ('velocity', 'Speed source', 'Choose the velocity components used for the number.'),
                ('velo_fps', 'Updates / sec', 'Set to zero for the movie frame rate.'),
                ('velo_align', 'Position', 'Horizontal and vertical position.'),
                ('velo_anchor', 'Anchor', 'Horizontal position of the digits inside the speed field.'),
            ],
        )
        self.group(
            right,
            'Typography',
            'Choose a font installed in Windows for CS:S.',
            [
                ('velo_font', 'Font family', 'Select or type an installed family name.'),
                ('velo_font_size', 'Font size', '16–192 pixels.'),
                ('velo_font_weight', 'Weight', 'Font weight preferred by DirectWrite.'),
                ('velo_font_style', 'Slant', 'Normal, italic or oblique.'),
                ('velo_color', 'Text · RGBA', 'Red, green, blue and alpha, each 0–255.'),
                ('velo_border_color', 'Outline · RGBA', 'Used for the border or shadow.'),
                ('velo_border_size', 'Border width', 'Choose a border or a shadow. Set to zero to disable.'),
                (
                    'velo_shadow_offset',
                    'Shadow offset',
                    'Choose a shadow or a border. Set to zero to disable.',
                ),
            ],
        )
        self.example(left)

    def keys(self):
        left, right = self.columns('Keys && credits')
        self.group(
            left,
            'Inputs',
            'Keys follow the original recording at 100 Hz. The crouch display uses the player hull when available.',
            [
                ('show_keys', 'Show keys', 'A cut may override visibility.'),
                ('input_style', 'Style', 'Choose the TrickSurf keypad or the original SVR arrows.'),
                ('key_scale', 'Scale · %', '50–500% of the normal key size.'),
                ('input_align', 'Position', '−100 is left or top, 100 is right or bottom.'),
                (
                    'input_active_color',
                    'Pressed · RGBA',
                    'Auto follows each clip’s accent. Click the swatch for a fixed color.',
                ),
                ('input_inactive_color', 'Released · RGBA', 'Red, green, blue and opacity, each 0–255.'),
            ],
        )
        self.group(
            right,
            'Theme & credits',
            'Cuts with their own theme or visibility settings keep those choices.',
            [
                ('theme', 'Theme', 'Controls panels, accents and automatic key color.'),
                ('show_credit', 'Show credits', 'Display the trick name and the surfer.'),
            ],
        )
        self.example(right)
        right.addWidget(
            description(
                'Use the HUD designer for individual cuts. Clip layouts take priority over these defaults.'
            )
        )

    def capture(self):
        left, right = self.columns('Capture')
        self.group(
            left,
            'CS:S session',
            'Use Auto for game lighting or lock the HDR scale for more consistent brightness.',
            [
                (
                    'hdr_percent',
                    'HDR scale · %',
                    'Applies after start commands. Saving a new scale restarts Live CS:S.',
                ),
                ('headless', 'Headless', 'Render on a private desktop or in Gamescope.'),
            ],
        )
        self.group(
            left,
            'On this computer',
            'These preferences stay local when sharing a project.',
            [
                ('folder', 'Output folder', 'Default movie directory. Leave blank to ask each time.'),
                ('auto_review', 'Review exports', 'Open the finished movie for frame inspection.'),
            ],
        )
        card = QFrame()
        card.setObjectName('card')
        box = QVBoxLayout(card)
        box.setContentsMargins(17, 14, 17, 15)
        box.setSpacing(12)
        box.addWidget(label('Game & movie commands', 'heading'))
        box.addWidget(
            description(
                'Studio uses cstrike_steam.ini for the game path and arguments. The movie settings control resolution and sound.'
            )
        )
        box.addLayout(row(button('Launch settings…', lambda: self.open_file(config.GAME_FILE)), None))
        box.addWidget(
            description(
                'SVR runs the required movie commands first, then your local overrides. Only enter commands you trust.'
            )
        )
        box.addLayout(
            row(
                button('Start commands…', lambda: self.open_file(config.START_USER)),
                button('End commands…', lambda: self.open_file(config.END_USER)),
                None,
            )
        )
        box.addWidget(
            description(
                'Lag compensation applies to conventional demos. Playlists always sample recorded inputs on their original ticks.'
            )
        )
        right.addWidget(card)

    def pick_folder(self):
        field = self.fields['folder']
        folder = QFileDialog.getExistingDirectory(
            self, 'Default movie directory', field.text() or str(core.ROOT)
        )
        if folder:
            field.setText(folder)

    def fill(self, values):
        self.loading = True
        for key, control in self.fields.items():
            if key not in values:
                continue
            value = values[key]
            if key in EDIT_CHOICES:
                control.setCurrentText(str(value))
            elif isinstance(control, QComboBox):
                control.setCurrentIndex(control.findData(value))
            elif isinstance(control, QCheckBox):
                control.setChecked(value)
            elif isinstance(control, QLineEdit):
                control.setText(value)
            else:
                control.setValue(value)
        self.loading = False
        self.changed()

    def field_value(self, key):
        control = self.fields[key]
        if key in EDIT_CHOICES:
            try:
                return config.decode_value(key, control.currentText().strip())
            except ValueError as exc:
                raise ValueError(f'{self.labels[key].text()} — {exc}') from exc
        if isinstance(control, QComboBox):
            return control.currentData()
        if isinstance(control, QCheckBox):
            return control.isChecked()
        if isinstance(control, QLineEdit):
            return control.text().strip()
        if isinstance(control, Exposure):
            # The project can store more precision than the spin box displays.
            original = self.window.workspace.options[key]
            if round(original, control.decimals()) == control.value():
                return original
        return control.value()

    def has_draft(self, key):
        try:
            return self.field_value(key) != self.window.workspace.options[key]
        except ValueError:
            return True  # Incomplete text must survive project undo too.

    def values(self):
        result = {key: self.field_value(key) for key in self.fields}
        config.validate_settings({k: result[k] for k in config.RENDER_DEFAULTS})
        config.check_combination(result)
        return result

    def changed(self):
        if self.loading:
            return
        dnx = self.fields['video_encoder'].currentData() == 'dnxhr'
        for key, enabled in (
            ('crf', not dnx),
            ('preset', not dnx),
            ('video_x264_intra', not dnx),
            ('video_dnxhr_profile', dnx),
            ('exposure', self.fields['samples'].currentText() != '1'),
        ):
            self.fields[key].setEnabled(enabled)
            self.labels[key].setEnabled(enabled)
        self.fields['input_active_color'].update_swatch()
        try:
            opts = self.values()
            audio = 'AAC' if opts['audio_enabled'] else 'Silent'
            self.summary.setText(f'{config.codec_text(opts)}   /   {opts["fps"]} fps   /   {audio}')
            self.summary.setStyleSheet('color:' + THEMES[opts['theme']])
            profile = {k: str(v) for k, v in config.profile(opts).items()}
            for example in self.examples:
                example.profile = profile
                example.update()
            pending = any(opts[k] != self.window.workspace.options[k] for k in opts)
        except ValueError as exc:
            self.summary.setText(str(exc))
            self.summary.setStyleSheet('color:#ffac96')
            # An existing project may already contain an incompatible combination.
            pending = any(self.has_draft(key) for key in self.fields)
        self.pending = pending
        self.save_button.setText('Save settings  •' if pending else 'Save settings')
        self.window.workspace.sync_settings_draft(self)

    def reset(self):
        self.fill(DEFAULTS | self.window.workspace.ini_defaults)
        self.window.message('TrickSurf defaults loaded. Choose Save settings to apply.')

    def refresh_base(self):
        self.window.workspace.reload_profile()
        self.describe_source()

    def reload_ini(self):
        self.refresh_base()
        self.fill(self.window.workspace.ini_defaults)
        self.window.message('TrickSurf profile reloaded. Choose Save settings to apply.')

    def import_ini(self):
        path, _ = QFileDialog.getOpenFileName(
            self, 'Import an SVR movie profile', str(core.ROOT / 'examples'), 'SVR profiles (*.ini)'
        )
        if not path:
            return
        try:
            options = config.import_profile(Path(path).read_text(encoding='utf-8-sig'), self.values())
            self.fill(options)
            self.window.message(f'Loaded {Path(path).name}. Choose Save settings to apply.')
        except (OSError, ValueError) as exc:
            self.window.fail(exc)

    def export_ini(self):
        try:
            text = config.profile_text(self.values())
            path, _ = QFileDialog.getSaveFileName(
                self,
                'Export the SVR profile',
                str(core.ROOT / 'movie.ini'),
                'SVR profiles (*.ini)',
                options=QFileDialog.Option.DontConfirmOverwrite,
            )
            if not path:
                return
            target = Path(path)
            if not target.suffix:
                target = target.with_suffix('.ini')
            if target.suffix.lower() != '.ini' or target.name.lower().endswith('.replay.ini'):
                raise ValueError('Choose a movie profile ending in .ini. Replay overrides use .replay.ini.')
            if target.resolve().is_relative_to((core.RUNTIME / 'data').resolve()):
                raise ValueError('Use INI & CFG files to edit installed SVR profiles.')
            before = config.original_bytes(target)
            content = config.edit_bytes(text, before)
            if before is not None and before != content:
                answer = QMessageBox.question(
                    self,
                    'Replace exported profile',
                    f'Back up and replace {target.name}?',
                    QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
                    QMessageBox.StandardButton.Cancel,
                )
                if answer != QMessageBox.StandardButton.Save:
                    return
            backup = config.save_file(target, content, before)
            extra = f'  ·  Backup {backup.name}' if backup else ''
            self.window.message(f'Exported {target.name}{extra}')
        except (OSError, ValueError) as exc:
            self.window.fail(exc)

    def files(self):
        self.open_file(config.TRICKSURF_PROFILE)

    def preview_profile(self):
        try:
            self.open_file(None, config.profile_text(self.values()))
        except ValueError as exc:
            self.window.fail(exc)

    def open_file(self, name, preview=None, find=''):
        dialog = ConfigFiles(self, name, preview)
        if find:
            dialog.find.setText(find)
            dialog.next_match()
        dialog.exec()
        if dialog.changed_files:
            self.refresh_base()
            if dialog.changed_files.intersection(config.PROFILE_FILES):
                self.window.message(
                    'Local profile saved. Reload INIs to use the new values in these controls.'
                )
            else:
                self.window.message('Local files saved. Changes take effect the next time the game starts.')
        dialog.deleteLater()

    def save(self):
        try:
            values = self.values()
            if values['folder'] and not Path(values['folder']).is_dir():
                raise ValueError('Choose an existing output folder.')
        except ValueError as exc:
            self.window.fail(exc)
            return
        self.window.workspace.settings_changed(values)
