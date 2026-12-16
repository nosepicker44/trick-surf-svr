"""Optional playlist-only HUD layout and source-tick animation controls."""

import json
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QGridLayout,
    QInputDialog,
    QListWidget,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from tricksurf import config, core
from tricksurf.engine import BASE_LAYOUT
from tricksurf.storage import save_json
from tricksurf.themes import DEFAULT_THEME, THEMES, accent_color
from tricksurf.ui.widgets import CENTER, KEYS, ThemePicker, button, label, resize_for_screen, row

FONTS = ('Profile', 'Arial', 'Segoe UI', 'Verdana', 'Courier New')
COMPONENTS = ('Credit', 'Speed', 'Keys')
VISIBLE = ('title_enabled', 'velo_enabled', 'input_enabled')
WEIGHTS = dict(zip(config.WEIGHTS, (
    QFont.Weight.Thin, QFont.Weight.ExtraLight, QFont.Weight.Light, QFont.Weight.Light, QFont.Weight.Normal,
    QFont.Weight.Medium, QFont.Weight.DemiBold, QFont.Weight.Bold, QFont.Weight.ExtraBold,
    QFont.Weight.Black, QFont.Weight.Black,
)))


def profile_align(profile):
    return (0, -100, *config.vector(profile.get('velo_align', '-100 100')),
            *config.vector(profile.get('input_align', '100 100')))


def profile_ink(profile, key):
    return QColor(*config.vector(profile.get(key, config.ADVANCED[key]), True))


def hud_colors(theme, rgb, profile, colors):
    """Use the same colors for the offline preview and the designer's color dialogs."""
    accent = QColor(accent_color(theme, rgb))
    active = accent
    if rgb < 0 and profile.get('input_active_color', 'auto') != 'auto':
        active = profile_ink(profile, 'input_active_color')
    ink = [
        QColor.fromRgb(v) if v >= 0 else default
        for v, default in zip(colors, (QColor('white'), profile_ink(profile, 'velo_color'), active))
    ]
    return accent, ink


def hud_inset(w, h, theme):
    # The native compositor reserves 16 or 28 pixels per 900 output lines.
    return min(w, h) / 900 * (16 if theme == 'classic' else 28)


def feather(p, box, rx, ry):
    """Soft backing keeps floating text legible on bright sky and ramps."""
    gradient = QRadialGradient(0, 0, 1)
    for radius in (0, .25, .5, .75, 1):
        gradient.setColorAt(radius, QColor(0, 0, 0, round(158 * (1 - radius ** 2) ** 3)))
    p.save()
    p.translate(box.center())
    p.scale(rx, ry)
    p.fillRect(QRectF(-1, -1, 2, 2), gradient)
    p.restore()


def rounded_panel(p, box, radius, color):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawRoundedRect(box, radius, radius)


def pressed_ink(fill):
    # Match ProcState::input_draw_tricksurf, including saturated clip accents.
    brightness = .2126 * fill.redF() + .7152 * fill.greenF() + .0722 * fill.blueF()
    return QColor('#0d1a1a') if brightness > .5 else QColor('white')


def paint_hud(p, w, h, info, profile, pose):
    """Offline preview and HUD designer. Live and encoded views always use native D2D."""
    layout = info.get('layout', BASE_LAYOUT)
    theme = info['hud_theme'] or profile.get('hud_theme', DEFAULT_THEME)
    accent, ink = hud_colors(theme, info['accent'], profile, layout[6:9])
    idle = profile_ink(profile, 'input_inactive_color')
    defaults = profile_align(profile)
    boxes = [QRectF() for _ in COMPONENTS]
    panel = QColor(25, 21, 16, 210) if theme == 'ember' else QColor(14, 19, 23, 210)
    p.save()
    p.setOpacity(layout[12] / 100)
    inset = hud_inset(w, h, theme)
    # Keep typography legible in small offline panels.
    base = max(.38, min(w, h) / 900)
    spacing = layout[13] / 100
    classic, glass = theme == 'classic', theme == 'glacier'
    mono, ember = theme == 'mono', theme == 'ember'

    def font(size, bold=True, speed=False):
        family = 'Arial' if not speed else profile.get('velo_font', 'Arial')
        f = QFont(FONTS[layout[14]] if layout[14] else family)
        f.setPixelSize(max(5, round(size)))
        if speed:
            f.setWeight(WEIGHTS[profile.get('velo_font_weight', 'semibold')])
            f.setItalic(profile.get('velo_font_style', 'normal') != 'normal')
        else:
            f.setBold(bold)
        p.setFont(f)

    def position(i, bw, bh):
        a, b = (layout[k] if layout[k] != -101 else defaults[k] for k in (2 * i, 2 * i + 1))
        bw, bh = min(bw, w - 2 * inset), min(bh, h - 2 * inset)
        bounds = QRectF(
            inset + (a + 100) / 200 * (w - bw - 2 * inset),
            inset + (b + 100) / 200 * (h - bh - 2 * inset),
            bw,
            bh,
        )
        boxes[i] = bounds
        return bounds

    def text(rect, value, color):
        p.setPen(QColor('#90000000'))
        p.drawText(rect.translated(1, 1), CENTER, value)
        p.setPen(color)
        p.drawText(rect, CENTER, value)

    def enabled(i):
        k = VISIBLE[i]
        return info[k] == 1 or (info[k] < 0 and profile.get(k, '1') == '1')

    def credit():
        s = base * layout[9] / 100
        title = info['title']
        name = 'by ' + info['player'] if info['player'] else ''
        limit = max(1, int(min(760 * s, w - 2 * inset - 24 * s)))
        font((23 if glass else 19 if ember else 22) * s, not mono)
        title_font = p.font()
        title = p.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, limit)
        tw, th = p.fontMetrics().horizontalAdvance(title), p.fontMetrics().height()
        font((14 if glass or mono else 16) * s, False)
        name = p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, limit)
        nw, nh = p.fontMetrics().horizontalAdvance(name), p.fontMetrics().height() if name else 0
        gap = 5 * s
        inline = ember and name and (len(title) + len(name) + 1) * 12 * s < limit and tw + gap + nw <= limit
        width, height = (tw + gap + nw, th) if inline else (max(tw, nw), th + nh)
        box = position(0, width + 24 * s, height + 8 * s)
        if classic or ember:
            rounded_panel(p, box, (12 if ember else 4) * s, panel)
        else:
            feather(p, box, box.width() + 110 * s, box.height() + 63 * s)
        x, y = box.center().x(), box.y() + 4 * s
        if name:
            byline = QRectF(x + width / 2 - nw, y, nw, th) if inline else QRectF(x - nw / 2, y + th, nw, nh)
            text(byline, name, ink[0] if glass or mono else accent)
            if (glass or mono) and min(byline.left(), w - byline.right()) >= 31 * s:
                rule = (21 if glass else 11) * s
                for edge in (byline.left() - 10 * s - rule, byline.right() + 10 * s):
                    p.fillRect(QRectF(edge, byline.center().y(), rule, max(1, 1.25 * s)), accent)
        p.setFont(title_font)
        text(QRectF(x - width / 2, y, tw if inline else width, th), title, ink[0])

    if enabled(1):
        s = base * layout[10] / 100
        v = pose.velocity
        length = profile.get('velo_length', 'xy')
        speed = abs(v[2]) if length == 'z' else math.hypot(*v[: 3 if length == 'xyz' else 2])
        digits = str(int(speed + .5))
        badge = profile.get('velo_style', 'tricksurf') == 'tricksurf'
        size = int(profile.get('velo_font_size', 28)) * s
        if badge and not classic:
            size *= 1.16
        font(size, speed=True)
        fm = p.fontMetrics()
        width = max(fm.horizontalAdvance(digits), fm.horizontalAdvance('000' if badge and classic else '0000'))
        gap = (size * .22 * spacing + size) if badge else 0
        pad = size * .38 if badge and (classic or ember) else 0
        mark = 22 * s if badge and glass else 0
        box = position(1, width + gap + pad * 2 + mark, fm.height() + pad)
        if pad:
            rounded_panel(p, box, (4 if classic else 9) * s, panel)
        elif badge:
            feather(p, box, box.width() * 1.35, box.height() + 62 * s)
        if mark:
            p.setPen(QPen(accent, max(1., 3 * s)))
            for i in (2, 8):
                x = box.x() + i * s
                p.drawLine(QPointF(x, box.center().y() + size * .35), QPointF(x + 7 * s, box.center().y() - size * .35))
        alignment = {'left': 0, 'center': .5, 'right': 1}[profile.get('velo_anchor', 'right')]
        x = box.x() + pad + mark + alignment * (width - fm.horizontalAdvance(digits))
        path = QPainterPath()
        path.addText(x, box.center().y() + fm.capHeight() / 2, p.font(), digits)
        shadow = int(profile.get('velo_shadow_offset', 0)) * base
        border = int(profile.get('velo_border_size', 0)) * base
        outline = profile_ink(profile, 'velo_border_color')
        if shadow:
            p.fillPath(path.translated(shadow, shadow), outline)
        p.fillPath(path, ink[1])
        if border:
            p.strokePath(path, QPen(outline, border))
        if badge:
            font(size * (.54 if classic else .42), speed=True)
            unit_ink = QColor('#c7d1d6') if classic else accent
            text(QRectF(box.right() - pad - size, box.y(), size, box.height()), 'u/s', unit_ink)
    if enabled(2):
        s = min(
            base * layout[11] / 100 * int(profile.get('input_scale', 100)) / 100,
            (w - 2 * inset) / 170,
            (h - 2 * inset) / 98,
        )
        if profile.get('input_style') == 'arrows':
            s = min(s, (h - 2 * inset) / 196, (w - 2 * inset) / 176)
            box = position(2, 176 * s, 196 * s)
            arrow = QPolygonF([QPointF(x, y) for x, y in [(12,-24), (-12,0), (12,24)]])
            p.save()
            p.translate(box.topLeft())
            p.scale(s, s)
            for x, y, angle, bit in ((32,68,0,128), (52,68,0,512), (144,68,180,256),
                                     (124,68,180,1024), (88,32,90,8), (88,104,-90,16)):
                p.save()
                p.translate(x, y)
                p.rotate(angle)
                p.setPen(QPen(ink[2] if pose.buttons & bit else idle, 6))
                p.drawPolyline(arrow)
                p.restore()
            font(24)
            for i, (name, bit) in enumerate((('JUMP', 2), ('DUCK', 4))):
                text(QRectF(0, 140 + 24 * i, 176, 26), name, ink[2] if pose.buttons & bit else idle)
            p.restore()
        else:
            kw, kh = (52, 27) if classic else (49, 25)
            gap = (4 if classic else 1 if glass else 3) * spacing
            pad = 4 if glass else 0
            bw, bh = 3 * kw + 2 * (gap + pad), 3 * kh + 2 * (gap + pad)
            box = position(2, bw * s, bh * s)
            if glass:
                rounded_panel(p, box, 9 * s, QColor(9, 19, 31, 196))
            elif mono:
                feather(p, box, 1.18 * box.width(), 1.62 * box.height())
            # Scale the labels with the tiles, even below a five-pixel font.
            p.save()
            p.translate(box.topLeft())
            p.scale(s, s)
            font(16 if classic else 14)
            widest = p.fontMetrics().horizontalAdvance('+right')
            if widest > kw - 2:
                key_font = p.font()
                key_font.setStretch(int(100 * (kw - 2) / widest))
                p.setFont(key_font)
            if glass or mono:
                for n in (1, 2):
                    y = pad + n * (kh + gap) - gap
                    p.fillRect(QRectF(pad + 5, y, bw - 2 * pad - 10, 1), QColor(255, 255, 255, 36 if glass else 74))
            pressed = pressed_ink(ink[2])
            radius = 5 if glass else 2 if mono else 4
            for i, (name, bit) in enumerate(KEYS):
                tile = QRectF(pad + i % 3 * (kw + gap), pad + i // 3 * (kh + gap), kw, kh)
                active = bool(pose.buttons & bit)
                if active or classic or ember:
                    rounded_panel(p, tile, radius, ink[2] if active else panel)
                p.setPen(pressed if active else idle)
                p.drawText(tile, CENTER, name)
            p.restore()
    if enabled(0):
        credit()
    p.restore()
    return boxes


class Canvas(QWidget):
    def __init__(self, designer):
        super().__init__()
        self.designer = designer
        self.setFixedSize(608, 342)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.drag = None
        self.boxes = []
        self.background = None
        w = designer.window
        if w.view.scene:
            self.background = w.view.map_image(self.width(), self.height()).copy()

    def paintEvent(self, event):
        d = self.designer
        w, h = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor('#0d1720'))
        if self.background:
            p.drawImage(self.rect(), self.background)
        else:
            d.window.view.draw_path(p, w, h)
        info = d.original if d.compare.isChecked() else d.effective()
        self.boxes = paint_hud(p, w, h, info, d.window.workspace.profile, d.window.view.pose)
        if d.guides.isChecked():
            p.setPen(QPen(QColor('#88d0efff'), 1, Qt.PenStyle.DashLine))
            theme = info['hud_theme'] or d.window.workspace.options['theme']
            inset = hud_inset(w, h, theme)
            p.drawRect(QRectF(inset, inset, w - 2 * inset, h - 2 * inset))
            p.drawLine(w // 2, 0, w // 2, h)
            p.drawLine(0, h // 2, w, h // 2)
        if not d.compare.isChecked():
            p.setPen(QPen(QColor(THEMES[d.theme.currentData()]), 1, Qt.PenStyle.DotLine))
            for box in self.boxes:
                if not box.isEmpty():
                    p.drawRect(box.adjusted(-2, -2, 2, 2))
        p.end()

    def mousePressEvent(self, event):
        if self.designer.compare.isChecked():
            return
        for i in reversed(range(len(self.boxes))):
            box = self.boxes[i]
            if box.adjusted(-3, -3, 3, 3).contains(event.position()) and not box.isEmpty():
                self.drag = i, event.position() - box.topLeft(), box.size()
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                return

    def mouseMoveEvent(self, event):
        if self.drag is None:
            return
        i, offset, size = self.drag
        loc = event.position() - offset
        inset = hud_inset(self.width(), self.height(), self.designer.theme.currentData())
        for k, v, extent in [
            (i * 2, loc.x(), self.width() - size.width()),
            (i * 2 + 1, loc.y(), self.height() - size.height()),
        ]:
            alignment = round((v - inset) / max(1, extent - 2 * inset) * 200 - 100)
            self.designer.fields[k].setValue(max(-100, min(100, alignment)))

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)


def read_presets(path):
    if not path.exists():
        return {}
    presets = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(presets, dict):
        raise ValueError('Invalid HUD preset file')
    return presets


def preset_values(values, clip):
    if (
        not isinstance(values, dict)
        or set(values) - {'accent'} != {'hud_layout', 'hud_theme', *VISIBLE}
        or not all(isinstance(v, str) for v in values.values())
    ):
        raise ValueError('Invalid HUD preset')
    core.Recording(core.Clip(clip.map, clip.file, clip.options | values))
    return values


class Designer(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setWindowTitle('HUD designer')
        self.original = window.playlist.rec.info.copy()
        self.path = window.workspace.data_dir / 'hud-presets.json'
        self.presets = read_presets(self.path)
        outer = QVBoxLayout(self)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        outer.addWidget(self.scroll)
        body = QWidget()
        root = QVBoxLayout(body)
        root.setContentsMargins(0, 0, 0, 0)
        self.scroll.setWidget(body)
        self.guides = QCheckBox('Safe area')
        self.guides.setChecked(True)
        self.compare = QCheckBox('Show before')
        self.presets_box = QComboBox()
        self.presets_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.presets_box.setMinimumContentsLength(20)
        self.presets_box.addItems(['Presets…', *sorted(self.presets)])
        root.addLayout(
            row(self.presets_box, button('Save preset…', self.save_preset), None, self.compare, self.guides)
        )
        self.canvas = Canvas(self)
        root.addWidget(self.canvas, 0, CENTER)
        root.addWidget(
            label('Drag components or enter alignments. This guide approximates the native HUD.', 'muted')
        )
        grid = QGridLayout()
        root.addLayout(grid)
        self.fields = {}
        self.colors = list(self.original['layout'][6:9])
        self.visible = []
        for x, name in enumerate(('Visible', 'Horizontal', 'Vertical', 'Size %', 'Color', '')):
            grid.addWidget(label(name, 'muted'), 0, x)
        self.color_buttons = []
        for i, name in enumerate(COMPONENTS):
            toggle = QCheckBox(name)
            self.visible.append(toggle)
            toggle.toggled.connect(self.canvas.update)
            grid.addWidget(toggle, i + 1, 0)
            for col, k in enumerate((2 * i, 2 * i + 1, i + 9), 1):
                grid.addWidget(self.number(k, -101 if k < 6 else 50, 100 if k < 6 else 200), i + 1, col)
            color = button('Color', lambda checked=False, n=i: self.pick(n))
            self.color_buttons.append(color)
            grid.addWidget(color, i + 1, 4)
            grid.addWidget(button('Auto', lambda checked=False, n=i: self.set_color(n, -1)), i + 1, 5)
        self.theme = ThemePicker()
        self.theme.setMinimumWidth(276)
        self.font_box = QComboBox()
        self.font_box.addItems(FONTS)
        self.opacity = self.number(12, 0, 100)
        self.spacing = self.number(13, 50, 200)
        root.addLayout(
            row(self.theme, self.font_box, label('Opacity %'), self.opacity, label('Spacing %'), self.spacing)
        )
        for signal in (
            self.compare.toggled,
            self.guides.toggled,
            self.theme.activated,
            self.font_box.currentIndexChanged,
        ):
            signal.connect(lambda *_: self.canvas.update())
        self.fill(self.original)
        self.initial = self.overrides()
        self.explicit_preset = False
        self.presets_box.activated.connect(self.restore_preset)
        self.feedback = label('', 'error')
        self.feedback.setWordWrap(True)
        self.feedback.hide()
        outer.addWidget(self.feedback)
        outer.addLayout(
            row(
                button('Reset layout', lambda: self.fill_layout(BASE_LAYOUT)),
                None,
                button('Cancel', self.reject),
                button(f'Apply to {len(window.playlist.selected_rows())} selected', self.submit, True),
            )
        )
        # Keep the actions visible even on a small display with Windows scaling.
        resize_for_screen(self, body.sizeHint().width() + 36, body.sizeHint().height() + 64)

    def number(self, k, lo, hi):
        box = QSpinBox()
        self.fields[k] = box
        box.setRange(lo, hi)
        if lo == -101:
            box.setSpecialValueText('Profile')
        box.valueChanged.connect(lambda *_: self.canvas.update())
        return box

    def fill(self, info):
        self.fill_layout(info['layout'])
        self.accent = info['accent']
        self.theme.setValue(info['hud_theme'] or self.window.workspace.options['theme'])
        for i, k in enumerate(VISIBLE):
            self.visible[i].setChecked(info[k] == 1 or info[k] < 0 and self.window.workspace.profile.get(k, '1') == '1')

    def fill_layout(self, values):
        self.font_box.setCurrentIndex(values[14])
        for k, field in self.fields.items():
            field.setValue(values[k])
        for i, color in enumerate(values[6:9]):
            self.set_color(i, color)

    def pick(self, i):
        _, ink = hud_colors(self.theme.currentData(), self.accent, self.window.workspace.profile, self.colors)
        color = QColorDialog.getColor(ink[i], self)
        if color.isValid():
            self.set_color(i, color.rgb() & 0xFFFFFF)

    def set_color(self, i, color):
        self.colors[i] = color
        b = self.color_buttons[i]
        b.setText('Theme' if color < 0 else f'#{color:06X}')
        b.setStyleSheet('' if color < 0 else f'border-bottom:3px solid #{color:06x};')
        self.canvas.update()

    def effective(self):
        values = BASE_LAYOUT.copy()
        values[6:9] = self.colors
        for k, field in self.fields.items():
            values[k] = field.value()
        values[14] = self.font_box.currentIndex()
        return dict(
            self.original,
            layout=values,
            hud_theme=self.theme.currentData(),
            accent=self.accent,
            **{k: int(self.visible[i].isChecked()) for i, k in enumerate(VISIBLE)},
        )

    def overrides(self):
        """A saved preset is a complete look, including effective profile choices."""
        info = self.effective()
        return dict(
            hud_theme=info['hud_theme'],
            accent='auto' if info['accent'] < 0 else f'#{info["accent"]:06X}',
            hud_layout=','.join(map(str, info['layout'])),
            **{k: str(info[k]) for k in VISIBLE},
        )

    def apply_selection(self):
        playlist = self.window.playlist
        values = self.overrides()
        if self.explicit_preset:
            playlist.bulk_options(values)
            return
        changes = {k: v for k, v in values.items() if v != self.initial[k]}
        if not changes:
            return
        rows = playlist.selected_rows()
        if 'hud_layout' not in changes or len(rows) == 1:
            playlist.bulk_options(changes, rows)
            return

        # The playlist stores all layout fields together. Merge only edited
        # indices into each cut's effective layout, including file defaults.
        layout = self.effective()['layout']
        edited = [i for i, value in enumerate(layout) if value != self.original['layout'][i]]
        updates = []
        for row_index in rows:
            clip = playlist.clips[row_index]
            inspection = playlist.inspections.inspect(clip)
            if inspection.problem:
                raise ValueError(f'Clip {row_index + 1} — {inspection.problem}')
            current = inspection.info['layout'].copy()
            for i in edited:
                current[i] = layout[i]
            updates.append((clip, ','.join(map(str, current))))
        # Only mutate after every recording was read, as a single undo step.
        for clip, merged in updates:
            clip.options.update(changes, hud_layout=merged)
        self.window.workspace.changed()
        playlist.reselect()

    def submit(self):
        try:
            self.apply_selection()
        except (OSError, ValueError) as exc:
            self.feedback.setText(str(exc))
            self.feedback.show()
            return
        self.accept()

    def save_preset(self):
        name, ok = QInputDialog.getText(self, 'Save HUD preset', 'Preset name')
        name = name.strip()
        if not ok or not name:
            return
        try:
            values = self.overrides()
            save_json(self.path, self.presets | {name: values})
            if name not in self.presets:
                self.presets_box.addItem(name)
            self.presets[name] = values
            self.feedback.hide()
        except (OSError, ValueError) as exc:
            self.feedback.setText(str(exc))
            self.feedback.show()

    def restore_preset(self, index):
        self.feedback.hide()
        if not index:
            self.fill(self.original)
            self.explicit_preset = False
            return
        try:
            values = self.presets[self.presets_box.itemText(index)]
            c = self.window.playlist.clip
            self.fill(core.Recording(core.Clip(c.map, c.file, c.options | preset_values(values, c))).info)
            self.explicit_preset = True
            self.compare.setChecked(False)
        except (OSError, ValueError, TypeError) as exc:
            self.feedback.setText(str(exc))
            self.feedback.show()


class KeyGraph(QWidget):
    def __init__(self, dialog):
        super().__init__()
        self.dialog = dialog
        self.setMinimumSize(510, 122)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setToolTip('Click or drag to choose a tick and value. Set point confirms the edit.')

    def coords(self):
        d = self.dialog
        key = d.track.currentData()
        points = d.curves[key]
        r = d.window.playlist.rec
        ticks = [r.start, r.end, d.tick.value(), *points] if r.valid else [0, r.count - 1]
        a = min(ticks)
        b = max(a + 1, max(ticks))
        _, lo, hi, _, _ = d.TYPES[key]
        # Show small camera offsets and short pauses at a useful scale.
        if key == 'freeze':
            hi = min(hi, max(1000, 1.2 * max([d.value.value(), *points.values()])))
        elif key.startswith('camera_'):
            hi = min(hi, max(30, 1.4 * max(abs(v) for v in [d.value.value(), *points.values()])))
            lo = -hi
        return key, points, a, b, lo, hi

    def paintEvent(self, event):
        key, points, a, b, lo, hi = self.coords()
        d = self.dialog
        w, h = self.width() - 72, self.height() - 40
        x = lambda t: 54 + int((t - a) * w / (b - a))
        y = lambda v: 14 + int((hi - v) * h / (hi - lo))
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#0d151f'))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QColor('#35495a'))
        for v in (lo, (lo + hi) / 2, hi):
            p.drawLine(54, y(v), 54 + w, y(v))
        r = d.window.playlist.rec
        if r.valid:
            p.fillRect(x(r.start), 14, max(1, x(r.end) - x(r.start)), h, QColor('#432c5a6e'))
        p.setPen(QColor('#a6b9c9'))
        p.drawText(6, 19, f'{hi:g}'[:6])
        p.drawText(6, 19 + h, f'{lo:g}'[:6])
        p.drawText(54, self.height() - 6, f'Tick {a}')
        p.drawText(self.width() - 65, self.height() - 6, str(b))
        ticks = sorted(points)
        p.setPen(QPen(self.palette().windowText().color(), 2))
        if ticks and key != 'freeze':
            start = a
            value = points[ticks[0]]
            for t in ticks:
                p.drawLine(x(start), y(value), x(t), y(points[t]))
                start, value = t, points[t]
            p.drawLine(x(start), y(value), x(b), y(value))
        p.setBrush(self.palette().windowText().color())
        for t, v in points.items():
            if key == 'freeze':
                p.drawLine(x(t), y(lo), x(t), y(v))
            p.drawEllipse(QPointF(x(t), y(v)), 3, 3)
        p.setPen(QPen(QColor('#ffc078'), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        pos = x(d.tick.value())
        p.drawLine(pos, 10, pos, h + 18)
        p.drawEllipse(QPointF(pos, y(d.value.value())), 5, 5)
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.scale = self.coords()[2:]
            self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton and hasattr(self, 'scale'):
            a, b, lo, hi = self.scale
            pos = event.position()
            self.dialog.tick.setValue(round(a + (b - a) * (pos.x() - 54) / (self.width() - 72)))
            self.dialog.value.setValue(hi - (hi - lo) * (pos.y() - 14) / (self.height() - 40))


class Curves(QDialog):
    TYPES = {
        'fov_keys': ('Field of view · degrees', 30, 140, 0, 90),
        'speed_keys': ('Speed · multiplier', 0.1, 4, 3, 1),
        'freeze': ('Freeze frame · ms', 1, 60000, 0, 500),
        'camera_x': ('Camera X · units', -4096, 4096, 2, 0),
        'camera_y': ('Camera Y · units', -4096, 4096, 2, 0),
        'camera_z': ('Camera Z · units', -4096, 4096, 2, 0),
        'camera_pitch': ('Camera pitch · degrees', -180, 180, 2, 0),
        'camera_yaw': ('Camera yaw · degrees', -360, 360, 2, 0),
    }

    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle('Camera and timing')
        resize_for_screen(self, 650, 525)
        self.window = window
        self.curves = {k: dict(window.playlist.rec.info[k]) for k in self.TYPES}
        self.camera = QComboBox()
        self.camera.addItem('Replay camera', 'recorded')
        self.camera.addItem('Cinematic offsets', 'cinematic')
        self.camera.setCurrentIndex(int(window.playlist.rec.info['camera'] == 'cinematic'))
        self.edited = set()
        box = QVBoxLayout(self)
        box.addLayout(row(label('Camera mode', 'muted'), self.camera, None))
        help_text = label(
            'Choose a source tick and value, then set a point. Values change linearly between '
            'points. Freezes hold the scene while fades continue. Cinematic offsets use world '
            'coordinates and angles relative to the replay. Check for walls in Live CS:S.',
            'muted',
        )
        help_text.setWordWrap(True)
        box.addWidget(help_text)
        self.track = QComboBox()
        for k, (name, *_) in self.TYPES.items():
            self.track.addItem(name, k)
        self.tick = QSpinBox()
        self.tick.setPrefix('Tick ')
        self.tick.setRange(0, window.playlist.rec.count - 1)
        self.tick.setValue(int(window.playlist.tick))
        self.value = QDoubleSpinBox()
        self.graph = KeyGraph(self)
        self.tick.valueChanged.connect(self.graph.update)
        self.value.valueChanged.connect(self.graph.update)
        self.camera.currentIndexChanged.connect(self.set_camera)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.choose)
        self.track.currentIndexChanged.connect(self.reload)
        self.status = label('', 'error')
        self.status.setWordWrap(True)
        self.summary = label('', 'ice')
        box.addLayout(row(self.track, self.tick, self.value, button('Set point', self.insert, True)))
        box.addWidget(self.graph)
        box.addWidget(self.list)
        box.addWidget(self.summary)
        box.addWidget(self.status)
        box.addLayout(
            row(
                button('Remove', self.remove),
                button('Clear track', self.clear),
                None,
                button('Cancel', self.reject),
                button('Apply to clip', self.submit, True),
            )
        )
        self.set_camera()
        self.reload()

    def set_camera(self, *_):
        enabled = self.camera.currentData() == 'cinematic'
        if not enabled and self.track.currentData().startswith('camera_'):
            self.track.setCurrentIndex(0)
        for index, key in enumerate(self.TYPES):
            if key.startswith('camera_'):
                self.track.model().item(index).setEnabled(enabled)
        if self.camera.currentData() != self.window.playlist.rec.info['camera']:
            self.edited.add('camera')
        else:
            self.edited.discard('camera')
        self.refresh()

    def reload(self):
        key = self.track.currentData()
        _, lo, hi, decimals, value = self.TYPES[key]
        self.value.setDecimals(decimals)
        self.value.setRange(lo, hi)
        self.value.setSingleStep(0.05 if key == 'speed_keys' else 50 if key == 'freeze' else 1)
        self.value.setValue(value)
        self.refresh()

    def choose(self, i):
        if i < 0:
            return
        tick = self.ticks[i]
        self.tick.setValue(tick)
        self.value.setValue(self.curves[self.track.currentData()][tick])

    def insert(self):
        key = self.track.currentData()
        self.curves[key][self.tick.value()] = self.value.value()
        self.edited.add(key)
        self.refresh()

    def remove(self):
        i = self.list.currentRow()
        if i < 0:
            return
        key = self.track.currentData()
        del self.curves[key][self.ticks[i]]
        self.edited.add(key)
        self.refresh()

    def clear(self):
        key = self.track.currentData()
        self.curves[key].clear()
        self.edited.add(key)
        self.refresh()

    def overrides(self):
        result = {
            k: ','.join(f'{t}:{v:.12g}' for t, v in sorted(self.curves[k].items())) or 'auto'
            for k in sorted(self.edited)
            if k != 'camera'
        }
        if 'camera' in self.edited:
            result['camera'] = self.camera.currentData()
        return result

    def refresh(self):
        key = self.track.currentData()
        points = self.curves[key]
        self.graph.update()
        self.list.clear()
        self.ticks = sorted(points)
        for t in self.ticks:
            self.list.addItem(f'Tick {t}     ·     {t / 100:.2f} s     →     {points[t]:g}')
        c = self.window.playlist.clip
        try:
            rec = core.Recording(core.Clip(c.map, c.file, c.options | self.overrides()))
            self.status.clear()
            self.summary.setText(f'Cut   {rec.start} – {rec.end}   ·   {rec.duration_ms / 1000:.3f} s')
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))

    def submit(self):
        if not self.status.text():
            self.accept()


def design(self):
    if not self.playlist.selected_rows() or self.playlist.index not in self.playlist.selected_rows():
        self.message('Select the cut to preview its HUD.')
        return
    self.playlist.pause()
    if self.playlist.change_timer.isActive():
        self.playlist.apply()
    if not self.playlist.rec or not self.view.pose:
        self.fail('Choose a playable recording for the HUD designer.')
        return
    try:
        dialog = Designer(self)
        dialog.exec()
        dialog.deleteLater()
    except (OSError, ValueError) as exc:
        self.fail(exc)


def keyframes(self):
    self.playlist.pause()
    if self.playlist.change_timer.isActive():
        self.playlist.apply()
    if not self.playlist.rec:
        self.fail('Choose a playable recording to edit keyframes.')
        return
    dialog = Curves(self)
    if dialog.exec() and dialog.edited:
        self.playlist.bulk_options(dialog.overrides(), [self.playlist.index])
    dialog.deleteLater()
