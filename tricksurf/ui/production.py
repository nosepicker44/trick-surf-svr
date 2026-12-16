"""Preflight, explicit grouping and persistent serial jobs."""

import shutil
import time
from copy import deepcopy
from pathlib import Path
from threading import Event

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHeaderView,
    QLineEdit,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from tricksurf import engine, config
from tricksurf.jobs import GROUPED, JOINED, SEPARATE, Journal, now, plan, recover_output
from tricksurf.ui.pages import save_preferences
from tricksurf.ui.playlist import duration
from tricksurf.ui.setup import Setup
from tricksurf.ui.widgets import Worker, button, label, row


class Jobs(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.summary = label('', 'muted')
        box.addLayout(
            row(
                self.summary,
                None,
                button('Add batch…', window.batch_dialog),
                button('Run queued', window.resume_queue, True),
                button('Stop queue', window.stop_batch),
            )
        )
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ['State', 'Output', 'Clips', 'Frames', 'Duration', 'Queued · UTC']
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for i, width in enumerate((114, 290, 62, 97, 114, 188)):
            self.table.setColumnWidth(i, width)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.currentCellChanged.connect(self.describe)
        box.addWidget(self.table, 1)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setMaximumHeight(120)
        box.addWidget(self.detail)
        box.addLayout(
            row(
                button('Retry selected', self.retry),
                button('Retry failed', self.retry_all),
                button('Cancel queued', self.cancel),
                None,
                button('Diagnostics', self.diagnostics),
                button('Open folder', self.folder),
                button('Open movie', self.open),
            )
        )

    def selected(self):
        i = self.table.currentRow()
        if 0 <= i < len(self.window.journal.rows):
            return self.window.journal.rows[i]

    def describe(self, *_):
        item = self.selected()
        if not item:
            return
        opts = item['settings']
        lines = [
            item['movie'],
            f'{opts["size"]}  ·  {opts["fps"]} fps  ·  {opts["samples"]} samples' + (f'  ·  CRF {opts["crf"]}' if opts['video_encoder'] != 'dnxhr' else ''),
        ]
        lines[-1] += '  ·  ' + config.codec_text(opts) + ('  ·  AAC' if opts['audio_enabled'] else '')
        if opts.get('hdr_percent'):
            lines[-1] += f'  ·  HDR scale {opts["hdr_percent"]}%'
        if item.get('reason'):
            lines.append(item['reason'])
        if item.get('logs'):
            lines.append('Logs   ' + item['logs'])
        self.detail.setPlainText('\n'.join(lines))

    def refresh(self, changed=None):
        history = self.window.journal
        entries = history.rows
        self.summary.setText(
            history.error
            or f'{sum(r["state"] == "Queued" for r in entries)} queued    ·    '
            f'{sum(r["state"] == "Complete" for r in entries)} complete    ·    '
            f'{sum(r["state"] in ("Failed", "Interrupted") for r in entries)} need attention'
        )
        redraw = changed is None or len(entries) != self.table.rowCount()
        self.table.setRowCount(len(entries))
        for i, item in enumerate(entries):
            if not redraw and item is not changed:
                continue
            for j, value in enumerate(
                [
                    item['state'],
                    Path(item['movie']).name,
                    len(item['indices']),
                    f'{item["frames"]:,}',
                    duration(item['frames'] / item['settings']['fps']),
                    item['created'][:19].replace('T', ' '),
                ]
            ):
                cell = QTableWidgetItem(str(value))
                cell.setToolTip(item.get('reason') or item['movie'])
                if j == 0:
                    cell.setForeground(
                        QColor(
                            '#9ae1c2'
                            if value == 'Complete'
                            else '#ffac96'
                            if value in ('Failed', 'Interrupted')
                            else '#91e4ff'
                        )
                    )
                self.table.setItem(i, j, cell)
        if entries and self.table.currentRow() < 0:
            self.table.selectRow(0)
        self.describe()

    def retry(self):
        item = self.selected()
        if item:
            self.window.retry_rows([item])

    def retry_all(self):
        self.window.retry_rows(
            [r for r in self.window.journal.rows if r['state'] in ('Failed', 'Interrupted')]
        )

    def cancel(self):
        item = self.selected()
        if item and item['state'] == 'Queued':
            item['state'] = 'Cancelled'
            self.window.persist_jobs(item)

    def folder(self):
        item = self.selected()
        if item:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(item['movie']).parent)))

    def diagnostics(self):
        item = self.selected()
        if not item or not item.get('logs'):
            self.window.message('No session log for this job. Check the selected job details.')
            return
        path = Path(item['logs'])
        self.window.page(6)
        self.window.setup_page.list_sessions(path)
        if self.window.setup_page.sessions.currentData() != str(path):
            self.window.message('The selected session logs are no longer available.')

    def open(self):
        item = self.selected()
        if item and Path(item['movie']).is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(item['movie']))


class Preflight(QDialog):
    def __init__(self, window, clips, movie=None, preview=False):
        super().__init__(window)
        self.window = window
        self.clips = clips
        self.settings = window.options.copy()
        self.preview = preview
        self.jobs = []
        self.cancelled = None
        self.setWindowTitle('Final preview' if preview else 'Render preflight')
        self.resize(780, 540)
        box = QVBoxLayout(self)
        self.mode = QComboBox()
        self.mode.addItems([JOINED, SEPARATE, GROUPED])
        self.folder = QLineEdit(
            str(movie.parent if movie else Path(self.settings['folder'] or window.folder))
        )
        self.extension = config.suffix(self.settings)
        self.template = QLineEdit(movie.name if movie else 'surf' + self.extension)
        form = QFormLayout()
        if not preview:
            form.addRow('Output', self.mode)
            form.addRow('Folder', row(self.folder, button('Browse…', self.browse)))
            form.addRow('Filename', self.template)
            box.addLayout(form)
        self.description = label('', 'muted')
        self.description.setWordWrap(True)
        box.addWidget(self.description)
        self.summary = label('', 'ice')
        self.summary.setWordWrap(True)
        self.summary.setMinimumHeight(3 * self.summary.fontMetrics().lineSpacing() + 4)
        box.addWidget(self.summary)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        box.addWidget(self.details, 1)
        warning = label(
            'Rendering runs CS:S and installs its replay camera and required maps. '
            'Keep Steam running. Close other CS:S sessions first.',
            'muted',
        )
        warning.setWordWrap(True)
        box.addWidget(warning)
        self.queue = button('Add to queue', lambda: self.submit(False))
        self.queue.setVisible(not preview)
        self.run = button('Render preview' if preview else 'Render now', lambda: self.submit(True), True)
        box.addLayout(
            row(button('Check again', self.check), None, button('Cancel', self.reject), self.queue, self.run)
        )
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.timeout.connect(self.check)
        self.mode.currentTextChanged.connect(self.mode_changed)
        self.folder.textChanged.connect(self.invalidate)
        self.template.textChanged.connect(self.invalidate)
        self.finished.connect(self.dismiss)
        self.mode_changed(JOINED, initial=True)
        self.check()

    def browse(self):
        name = QFileDialog.getExistingDirectory(self, 'Output folder', self.folder.text())
        if name:
            self.folder.setText(name)

    def mode_changed(self, mode, initial=False):
        if not initial:
            self.template.setText(
                {
                    JOINED: 'surf' + self.extension,
                    SEPARATE: '{index:03d} - {trick} - {player}' + self.extension,
                    GROUPED: '{index:02d} - {map}' + self.extension,
                }[mode]
            )
        self.description.setText(
            'One movie in playlist order. Repeated cuts are retained.'
            if mode == JOINED
            else (
                'One movie for every enabled occurrence. '
                if mode == SEPARATE
                else 'One movie per map, ordered by first appearance. Cuts stay in order within each map. '
            )
            + 'Use {index:03d}, {map}, {trick}, {player} or {file}.'
        )
        self.invalidate()

    def dismiss(self, *_):
        self.cleanup()
        self.window.preflight_dialog = None
        self.deleteLater()

    def cleanup(self, *_):
        if self.cancelled:
            self.cancelled.set()
        self.debounce.stop()

    def invalidate(self, *_):
        self.cleanup()
        self.jobs = []
        self.run.setEnabled(False)
        self.queue.setEnabled(False)
        self.summary.setText('Checking recordings, maps, timing and destination…')
        self.debounce.start(350)

    def check(self):
        self.invalidate()
        self.debounce.stop()
        self.cancelled = cancel = Event()
        mode = self.mode.currentText()
        name = self.template.text().strip()
        if mode == JOINED and name and not Path(name).suffix:
            name += self.extension
        try:
            folder = Path(self.folder.text()).expanduser().absolute()
        except (RuntimeError, OSError, ValueError) as exc:
            self.summary.setText('Choose an existing output folder.')
            self.details.setPlainText(str(exc))
            return
        clips, opts = self.clips, self.settings
        empty_folder = not self.folder.text().strip()
        inspector = self.window.inspections

        def inspect(_):
            jobs, errors = plan(clips, opts, mode, folder, name, inspector, cancel)
            if empty_folder:
                errors.append('Select an output folder.')
            free = shutil.disk_usage(folder).free if folder.is_dir() else 0
            if free <= 0:
                errors.append('No disk space available at the destination.')
            return jobs, errors, free

        def done(result):
            if cancel.is_set():
                return
            jobs, errors, free = result
            reserved = {
                str(Path(r['movie']).absolute()).casefold()
                for r in self.window.journal.rows
                if r['state'] in ('Queued', 'Running', 'Checking')
            }
            for job in jobs:
                if str(job.movie).casefold() in reserved:
                    errors.append(f'Already queued — {job.movie.name}')
            frames = sum(j.frames for j in jobs)
            fps = opts['fps']
            rate = self.window.journal.rate(opts)
            eta = duration(frames / rate) if rate else 'after a similar job'
            changes = sum(
                a.map.casefold() != b.map.casefold() for j in jobs for a, b in zip(j.clips, j.clips[1:])
            )
            self.summary.setText(
                f'{opts["size"]}   ·   {fps} fps   ·   {opts["samples"]} samples   ·   {len(jobs)} {self.extension[1:].upper()}   ·   '
                f'{frames:,} frames   ·   {duration(frames / fps)}\n{changes} map changes   ·   {free / 2**30:.2f} GiB free   ·   '
                f'Estimated render time    {eta}'
            )
            lines = [f'{len(errors)} issues to resolve', *errors, ''] if errors else ['Ready to render', '']
            audio = 'AAC audio' if opts.get('audio_enabled') else 'Silent'
            lines.insert(-1, f'{config.codec_text(opts)}   ·   {audio}')
            if opts.get('hdr_percent'):
                lines.insert(-1, f'Fixed HDR scale    {opts["hdr_percent"]}%')
            for j in jobs:
                ids = ', '.join(map(str, j.indices[:15])) + ('…' if len(j.indices) > 15 else '')
                lines.append(
                    f'{j.movie.name}    {j.frames:,} frames    {duration(j.frames / fps)}    clips {ids}'
                )
            self.details.setPlainText('\n'.join(lines))
            self.jobs = [] if errors else jobs
            self.run.setEnabled(
                bool(self.jobs) and not self.window.rendering and not self.window.batch_active
            )
            self.queue.setEnabled(bool(self.jobs))

        # A cancelled check can outlive the dialog. Its parent must stay alive.
        Worker(self.window, inspect, done, lambda _: None, lambda exc: done(([], [exc], 0))).start()

    def submit(self, start):
        if not self.jobs:
            return
        w = self.window
        if self.preview:
            w.queue_job(self.jobs[0].clips, self.jobs[0].movie, True, self.settings)
        else:
            try:
                added = w.journal.append(self.jobs)
            except (ValueError, OSError) as exc:
                self.details.setPlainText(str(exc))
                return
            w.jobs_page.refresh()
            if start:
                w.run_rows(added)
            else:
                w.page(5)
                w.message(f'Queued {len(added)} output(s).')
        self.accept()


class Production:
    def init_production(self):
        self.setup_done = self.options['setup_done']
        self.journal = Journal(self.data_dir / 'render-queue.json')
        self.batch_active = False
        self.batch_row = None
        self.batch_waiting = []
        self.batch_cancel = None
        self.preflight_dialog = None

    def production_pages(self):
        self.jobs_page = Jobs(self)
        self.setup_page = Setup(self)

    def choose_start(self, live, connect=True):
        if self.batch_active or self.rendering:
            self.fail('Wait for this render to finish first.')
            return
        self.setup_done = True
        self.options.update(setup_done=True, auto_live=live)
        self.global_options.update(setup_done=True, auto_live=live)
        self.defaults.fill(self.options)
        save_preferences(self)
        self.manual_offline = not live
        self.live_wanted = live
        if not live:
            self.pending_live = False
            self.auto_timer.stop()
            if self.job and self.job.live:
                self.stop_job()
        if connect:
            self.page(1 if live or not self.demo else 0)
            if live and not self.job:
                self.live()

    def batch_dialog(self):
        self.preflight(deepcopy(self.clips))

    def preflight(self, clips, movie=None, preview=False):
        self.pause()
        if self.preflight_dialog and self.preflight_dialog.isVisible():
            self.preflight_dialog.raise_()
            return
        self.preflight_dialog = Preflight(self, clips, movie, preview)
        self.preflight_dialog.open()

    def persist_jobs(self, row=None):
        try:
            self.journal.save()
            self.jobs_page.refresh(row)
            return True
        except (OSError, ValueError) as exc:
            self.batch_active = False
            self.batch_waiting = []
            self.fail(f'Paused the queue. Could not save render history. {exc}')
            return False

    def retry_rows(self, rows):
        retry = [r for r in rows if r['state'] in ('Failed', 'Interrupted', 'Cancelled')]
        if not retry:
            self.message('Choose a failed, cancelled or interrupted job.')
            return
        if self.batch_active or self.rendering:
            self.message('Stop the active batch before retrying.')
            return
        if not self.confirm_engine(
            f'Recheck and retry {len(retry)} output(s)? Existing movies will be preserved.'
        ):
            return
        for item in retry:
            item.update(state='Queued', reason='')
        if self.persist_jobs():
            self.run_rows(retry)

    def resume_queue(self):
        rows = [r for r in self.journal.rows if r['state'] == 'Queued']
        if not rows:
            self.message('No queued outputs. Add a batch or retry a failed job.')
            return
        if not self.batch_active and self.confirm_engine(f'Run {len(rows)} queued output(s)?'):
            self.run_rows(rows)

    def run_rows(self, rows):
        if self.batch_active or self.rendering:
            self.message('These outputs are queued. Run them after the current job.')
            return
        self.pending_live = False
        self.auto_timer.stop()
        self.batch_active = True
        self.batch_waiting = rows.copy()
        self.start_next()

    def more_jobs(self):
        return self.batch_active and any(r['state'] == 'Queued' for r in self.batch_waiting)

    def start_next(self):
        if not self.more_jobs() or self.wait_close:
            self.batch_active = False
            self.batch_waiting = []
            return
        row = self.batch_row = self.batch_waiting.pop(0)
        if row['state'] != 'Queued':
            self.batch_row = None
            QTimer.singleShot(0, self.start_next)
            return
        self.batch_cancel = cancel = Event()
        self.batch_start = time.monotonic()
        row.update(state='Checking', reason='')
        if not self.persist_jobs(row):
            self.batch_row = None
            return
        self.message('Checking ' + Path(row['movie']).name + '…')

        def check(_):
            j = self.journal.job(row)
            receipt = recover_output(row, engine.DIAGNOSTICS)
            if receipt:
                return j, [], receipt
            outputs, errors = plan(
                j.clips, j.settings, JOINED, j.movie.parent, j.movie.name, self.inspections, cancel
            )
            if row.get('config_hash') and config.command_digest(engine.core.RUNTIME) != row['config_hash']:
                errors.append('CS:S launch or movie commands changed. Check the settings and queue this output again.')
            if outputs and outputs[0].inputs != j.inputs:
                errors.append(
                    'A replay, its defaults or credits changed. Add this output again to review the changes.'
                )
            if outputs and outputs[0].frames != j.frames:
                errors.append('Recording timing changed. Add this output again to review its frame count.')
            return j, errors, False

        def ready(result):
            if row is not self.batch_row or self.batch_cancel is not cancel:
                return
            job, errors, recovered = result
            self.batch_cancel = None
            if cancel.is_set() or not self.batch_active:
                self.finish_batch_row(None, '')
            elif recovered:
                row['logs'] = str(recovered)
                self.finish_batch_row(job.movie, '', recovered=True)
            elif errors:
                self.finish_batch_row(None, '\n'.join(errors))
            else:
                row.update(state='Running', started=now())
                if not self.persist_jobs(row):
                    self.batch_row = None
                    return
                self.queue_job(job.clips, job.movie, settings=job.settings)

        Worker(self, check, ready, lambda _: None, lambda exc: ready((None, [exc], False))).start()

    def stop_batch(self):
        self.batch_waiting = []
        self.batch_active = False
        if self.batch_cancel:
            # Detach the cancelled scan before another batch can replace it.
            # Its eventual callback checks row identity and cancellation.
            self.batch_cancel.set()
            self.batch_cancel = None
            self.finish_batch_row(None, '')
        if self.batch_row:
            if self.next_job:
                self.next_job = None
                self.finish_batch_row(None, '')
            elif self.job and not self.job.live:
                self.stop_job()

    def finish_batch_row(self, result, error, job=None, recovered=False):
        row, self.batch_row = self.batch_row, None
        if row is None:
            return
        if result:
            row.update(
                state='Complete',
                reason='Recovered the completed movie from its matching session log.' if recovered else '',
            )
            if not recovered:
                row['elapsed'] = max(0.001, time.monotonic() - self.batch_start)
        elif error:
            row.update(state='Failed', reason=error)
        else:
            row.update(state='Cancelled', reason='Stopped by user')
        row['finished'] = now()
        if job and getattr(job, 'diagnostics', None):
            row['logs'] = str(job.diagnostics)
        self.persist_jobs(row)
        if error:
            self.fail(f'{Path(row["movie"]).name}  ·  {error.splitlines()[0].rstrip(". ")}. See Render queue.')
        if self.more_jobs():
            QTimer.singleShot(0, self.start_next)
        else:
            self.batch_active = False
            self.batch_waiting = []
