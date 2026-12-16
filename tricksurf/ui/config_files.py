"""Explicit, local-only editing for installed SVR files and user movie commands."""

from pathlib import Path
import re

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor, QFontDatabase, QKeySequence, QShortcut, QSyntaxHighlighter, QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from tricksurf import config, core
from tricksurf.ui.widgets import button, label, resize_for_screen, row

TITLES = {
    config.TRICKSURF_PROFILE: 'TrickSurf profile',
    config.BASE_PROFILE: 'SVR base profile',
    config.GAME_FILE: 'CS:S launch settings',
    config.START_USER: 'Start commands',
    config.END_USER: 'End commands',
    config.START: 'Required start commands',
    config.END: 'Required end commands',
    config.OTHER_GAMES[0]: 'CS:GO launch settings',
    config.OTHER_GAMES[1]: 'TF2 launch settings',
}
DETAILS = {
    config.TRICKSURF_PROFILE: 'Default for TrickSurf replays. Studio overrides take priority. Use Reload INIs on the settings page to read these changes.',
    config.BASE_PROFILE: 'Base profile for all games and conventional demos. The TrickSurf profile can override these values.',
    config.GAME_FILE: 'Use steam_path relative to steamapps or other_path for an absolute Windows path. Studio controls the window, resolution and sound.',
    config.START_USER: 'CS:S runs these commands after the required start commands. A fixed HDR scale applies last. Only add commands you trust.',
    config.END_USER: 'CS:S runs these commands after the required end commands. Only add commands you trust.',
}
BUILTIN = {config.START: config.START_USER, config.END: config.END_USER}
USER_FILE = {v: k for k, v in BUILTIN.items()}


class Highlights(QSyntaxHighlighter):
    def highlightBlock(self, text):
        if text.lstrip().startswith(('#', '//')):
            self.setFormat(0, len(text), QColor('#94a8ba'))
        else:
            start = text.find('=') if '=' in text else text.find(' ')
            if start > 0:
                self.setFormat(0, start, QColor('#91e4ff'))


class ConfigFiles(QDialog):
    def __init__(self, settings, name, preview=None):
        super().__init__(settings)
        self.settings = settings
        self.editor = settings.window
        self.name = None
        self.changed_files = set()
        self.preview = preview
        self.setWindowTitle('SVR configuration files' if name else 'Effective SVR profile')
        resize_for_screen(self, 865, 640)
        box = QVBoxLayout(self)
        box.setContentsMargins(19, 18, 19, 17)
        box.setSpacing(12)
        self.picker = QComboBox()
        if preview is not None:
            self.picker.addItem('Effective profile  /  unsaved controls included', None)
        for key, title in TITLES.items():
            if key not in config.OTHER_GAMES or (core.RUNTIME / 'data' / key).is_file():
                self.picker.addItem(f'{title}    /    {Path(key).name}', key)
        self.find = QLineEdit()
        self.find.setPlaceholderText('Find a setting')
        self.find.setClearButtonEnabled(True)
        self.find.returnPressed.connect(self.next_match)
        header = row(self.picker, self.find, button('Find next', self.next_match))
        header.setStretch(0, 2)
        header.setStretch(1, 1)
        box.addLayout(header)
        self.path_label = label('', 'caption')
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.hint = label('', 'muted')
        self.path_label.setWordWrap(True)
        self.hint.setWordWrap(True)
        box.addWidget(self.path_label)
        box.addWidget(self.hint)
        self.command_bar = QWidget()
        self.commands = QComboBox()
        helper = row(label('SVR command', 'caption'), self.commands, button('Edit override', self.override))
        helper.setContentsMargins(0, 0, 0, 0)
        helper.setStretch(1, 1)
        self.command_bar.setLayout(helper)
        box.addWidget(self.command_bar)
        self.text = QPlainTextEdit()
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.text.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.text.setStyleSheet(
            'QPlainTextEdit {font-family:Consolas, "DejaVu Sans Mono", monospace; background:#0d151f;'
            'border:1px solid #324457; border-radius:7px; padding:9px; selection-background-color:#225065;}'
        )
        self.highlight = Highlights(self.text.document())
        box.addWidget(self.text, 1)
        self.status = label('', 'muted')
        self.status.setWordWrap(True)
        box.addWidget(self.status)
        self.replace = button(
            'Use current controls',
            self.merge,
            hint='Preview these controls in tricksurf.ini. Review before saving the file.',
        )
        self.partner = button('', self.switch_partner)
        self.backup = button('Load backup…', self.load_backup, hint='Preview an earlier copy before saving')
        self.reload = button('Reload file', self.reload_current)
        self.save_button = button('Save file…', self.save, True)
        self.close_button = button('Close', self.reject)
        box.addLayout(
            row(
                self.reload,
                self.backup,
                self.replace,
                self.partner,
                None,
                self.close_button,
                self.save_button,
            )
        )
        self.picker.currentIndexChanged.connect(self.switch)
        self.text.modificationChanged.connect(self.modified)
        QShortcut(QKeySequence.StandardKey.Find, self, self.focus_find)
        QShortcut(QKeySequence.StandardKey.Save, self, self.save)
        self.read(name)

    def focus_find(self):
        self.find.setFocus()
        self.find.selectAll()

    def next_match(self):
        query = self.find.text()
        if not query or self.text.find(query):
            return
        self.text.moveCursor(QTextCursor.MoveOperation.Start)
        if not self.text.find(query):
            self.report('No match in this file.')

    def report(self, message, error=False):
        self.status.setText(str(message))
        self.status.setStyleSheet('color:#ffac96' if error else '')

    def modified(self, dirty):
        self.save_button.setEnabled(dirty and not self.text.isReadOnly())
        if dirty:
            self.report('Unsaved file changes    /    Save file writes to this installation only.')

    def discard(self):
        if not self.text.document().isModified():
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self,
            'Unsaved changes',
            f'Discard changes to {Path(self.name).name}?',
            buttons.Discard | buttons.Cancel,
            buttons.Cancel,
        )
        return answer == buttons.Discard

    def reject(self):
        if self.discard():
            super().reject()

    def switch(self, index):
        if self.discard():
            self.read(self.picker.itemData(index))
        else:
            self.select(self.name)

    def select(self, name):
        with QSignalBlocker(self.picker):
            self.picker.setCurrentIndex(self.picker.findData(name))

    def reload_current(self):
        if self.discard():
            self.read(self.name)

    def switch_partner(self):
        target = BUILTIN.get(self.name) or USER_FILE.get(self.name)
        if target and self.discard():
            self.read(target)

    def command_list(self):
        """Use the shipped command file as the reference. Only change the user file."""
        self.commands.clear()
        if self.name in USER_FILE:
            try:
                base = core.RUNTIME / 'data' / USER_FILE[self.name]
                for raw in base.read_text(encoding='utf-8-sig').splitlines():
                    command = raw.split('//')[0].strip().split(maxsplit=1)
                    if len(command) == 2 and re.fullmatch('[A-Za-z0-9_]+', command[0]):
                        key, value = command
                        self.commands.addItem(f'{key}    /    SVR default {value}', (key, value))
            except (OSError, ValueError):
                pass  # View required commands reports the file error.
        self.command_bar.setVisible(bool(self.commands.count()) and not self.text.isReadOnly())

    def override(self):
        if self.name not in USER_FILE or self.text.isReadOnly():
            return
        key, default = self.commands.currentData()
        # Highlight the last matching override, without rewriting custom scripts.
        doc = self.text.document()
        line = doc.lastBlock()
        while line.isValid():
            match = re.match(rf'^\s*{key}\s+([^\s;/]+)', line.text(), re.I)
            if match:
                cursor = QTextCursor(line)
                cursor.setPosition(line.position() + match.start(1))
                cursor.setPosition(line.position() + match.end(1), QTextCursor.MoveMode.KeepAnchor)
                break
            line = line.previous()
        else:
            cursor = QTextCursor(doc)
            cursor.movePosition(QTextCursor.MoveOperation.End)
            prefix = '\n' if cursor.block().text() else ''
            cursor.insertText(f'{prefix}{key} {default}')
            cursor.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor, len(default))
        self.text.setTextCursor(cursor)
        self.text.setFocus()
        self.report(f'Enter a value for {key}. Changing required capture settings can affect the output.')

    def load_backup(self):
        if self.name not in config.EDITABLE:
            return
        pattern = self.path.name + '.*.bak'
        selected, _ = QFileDialog.getOpenFileName(
            self, 'Preview configuration backup', str(self.path.parent), f'SVR backups ({pattern})'
        )
        if not selected:
            return
        try:
            backup = Path(selected)
            if (
                backup.is_symlink()
                or backup.parent.resolve() != self.path.parent.resolve()
                or not backup.match(pattern)
            ):
                raise ValueError(f'Choose a {self.path.name} backup next to the original file.')
            text = backup.read_text(encoding='utf-8-sig')
            if not self.discard():
                return
            self.text.setReadOnly(False)
            self.text.selectAll()
            self.text.insertPlainText(text)
            self.text.moveCursor(QTextCursor.MoveOperation.Start)
            self.report(f'Loaded {backup.name}. Review the contents and choose Save file to restore.')
        except (OSError, ValueError) as exc:
            self.report(exc, True)

    def read(self, name):
        self.name = name
        self.select(name)
        self.original = None
        self.text.setReadOnly(name not in config.EDITABLE)
        self.backup.setVisible(name in config.EDITABLE)
        self.command_bar.hide()
        self.replace.setVisible(name == config.TRICKSURF_PROFILE)
        self.partner.setVisible(name in USER_FILE or name in BUILTIN)
        self.partner.setText('Edit user commands' if name in BUILTIN else 'View required commands')
        self.reload.setVisible(bool(name))
        self.save_button.setVisible(name in config.EDITABLE)
        self.save_button.setEnabled(False)
        self.text.setPlaceholderText(
            '// Add one Source console command per line' if name in USER_FILE else ''
        )
        if not name:
            self.path_label.setText('Movie profile   /   Read only')
            self.hint.setText(
                'Preview of the settings staged for the renderer. Auto key color follows the theme. Use Export INI for a separate file.'
            )
            self.text.setPlainText(self.preview)
            self.report('Launch paths and CFG commands stay local.')
            return
        self.path = core.RUNTIME / 'data' / name
        self.backup.setEnabled(any(self.path.parent.glob(self.path.name + '.*.bak')))
        self.path_label.setText(str(self.path))
        hint = DETAILS.get(
            name,
            'Conventional SVR launcher only. TrickSurf Studio always uses CS:S for live preview and capture.',
        )
        if name in BUILTIN:
            hint = 'Required by SVR. Edit user commands to add overrides without changing this file.'
        self.hint.setText(hint)
        try:
            self.original = config.original_bytes(self.path)
            if self.original is None and name not in USER_FILE:
                raise ValueError('Missing required file. Restore it from the app package.')
            text = (self.original or b'').decode('utf-8-sig')
            self.text.setPlainText(text)
            self.command_list()
            if self.original is None:
                self.report('Optional file. Saving your first command creates it here.')
            elif name in BUILTIN:
                self.report('Read only    /    Runs before your local commands.')
            else:
                self.report('Local file    /    Saving creates a backup next to the original.')
        except (OSError, ValueError) as exc:
            self.report(exc, True)
            self.text.setPlainText('')
            self.text.setReadOnly(True)
            self.replace.hide()

    def merge(self):
        try:
            self.text.selectAll()
            self.text.insertPlainText(
                config.render_profile(self.text.toPlainText(), self.settings.values(), local=True)
            )
            self.text.moveCursor(QTextCursor.MoveOperation.Start)
            self.report('Review the updated TrickSurf profile. Save file to write these changes.')
        except ValueError as exc:
            self.report(exc, True)

    def save(self):
        if self.text.isReadOnly() or not self.text.document().isModified():
            return
        try:
            text = self.text.toPlainText()
            config.validate_file(self.name, text)
            content = config.edit_bytes(text, self.original)
            name = self.path.name
            message = f'Write {name} to this installation?'
            if self.original is not None:
                message += '\nThe original will be backed up next to it.'
            commands = self.name in config.COMMAND_FILES
            if commands:
                if self.editor.production.batch_active or self.editor.session.job and not self.editor.session.job.live:
                    raise ValueError('Finish or stop the render before changing launch settings or commands.')
                message += '\nQueued jobs using different commands will need a fresh preflight.'
                if self.editor.session.job:
                    message += '\nThis will stop Live CS:S. Reconnect to apply the changes.'
            answer = QMessageBox.question(
                self,
                'Save local SVR file',
                message,
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Save:
                return
            backup = config.save_file(self.path, content, self.original)
            if commands and self.editor.session.job and self.editor.session.job.live:
                self.editor.session.user_stop()
            self.changed_files.add(self.name)
            if backup:
                self.backup.setEnabled(True)
            self.original = content
            self.text.document().setModified(False)
            suffix = f'    /    Backup {backup.name}' if backup else ''
            self.report(f'Saved {name}{suffix}')
        except (OSError, ValueError) as exc:
            self.report(exc, True)
