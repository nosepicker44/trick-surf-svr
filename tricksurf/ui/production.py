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
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from tricksurf import engine, config
from tricksurf.jobs import GROUPED, JOINED, SEPARATE, Journal, now, plan, recover_output
from tricksurf.themes import THEMES
from tricksurf.ui.playlist_view import duration
from tricksurf.ui.setup import Setup
from tricksurf.ui.widgets import Worker, button, label, resize_for_screen, row


class Jobs(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.summary = label('', 'muted')
        self.summary.setWordWrap(True)
        self.summary.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.add_batch = button('Add batch…', window.production.batch_dialog)
        self.run_queued = button('Run queued', window.production.resume_queue, True)
        self.stop_queue = button('Stop queue', window.production.stop_batch)
        actions = row(self.summary, self.add_batch, self.run_queued, self.stop_queue)
        actions.setStretch(0, 1)
        box.addLayout(actions)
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
        self.table.itemSelectionChanged.connect(self.describe)
        box.addWidget(self.table, 1)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setMaximumHeight(120)
        box.addWidget(self.detail)
        self.retry_selected = button('Retry selected', self.retry)
        self.retry_failed = button('Retry failed', self.retry_all)
        self.cancel_queued = button('Cancel queued', self.cancel)
        self.show_logs = button('Diagnostics', self.diagnostics)
        self.open_folder = button('Open folder', self.folder)
        self.open_movie = button('Open movie', self.open)
        box.addLayout(
            row(
                self.retry_selected,
                self.retry_failed,
                self.cancel_queued,
                None,
                self.show_logs,
                self.open_folder,
                self.open_movie,
            )
        )
        self.update_actions()

    def selected(self):
        selection = self.table.selectionModel().selectedRows()
        rows = self.window.production.journal.rows
        if selection and selection[0].row() < len(rows):
            return rows[selection[0].row()]

    def update_actions(self):
        production = self.window.production
        history = production.journal
        item = self.selected() or {}
        state = item.get('state')
        movie = Path(item['movie']) if item else None
        logs = item.get('logs')
        idle = not (history.error or production.batch_active or self.window.session.rendering)
        self.add_batch.setEnabled(not history.error)
        self.run_queued.setEnabled(idle and any(r['state'] == 'Queued' for r in history.rows))
        self.stop_queue.setEnabled(production.batch_active)
        self.retry_selected.setEnabled(idle and state in ('Failed', 'Interrupted', 'Cancelled'))
        self.retry_failed.setEnabled(
            idle and any(r['state'] in ('Failed', 'Interrupted') for r in history.rows)
        )
        self.cancel_queued.setEnabled(not history.error and state == 'Queued')
        self.show_logs.setEnabled(bool(logs and (Path(logs) / 'session.json').is_file()))
        self.open_folder.setEnabled(movie is not None and movie.parent.is_dir())
        self.open_movie.setEnabled(state == 'Complete' and movie.is_file())

    def describe(self, *_):
        self.update_actions()
        item = self.selected()
        if not item:
            self.detail.setPlainText(self.window.production.journal.error)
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
        lines.extend(
            f'Clip {index:02d} · {clip.get("map") or "No map"}'
            for index, clip in zip(item['indices'], item.get('clips', ()))
        )
        self.detail.setPlainText('\n'.join(lines))

    def refresh(self, changed=None):
        history = self.window.production.journal
        entries = history.rows
        self.detail.setPlaceholderText(
            'Select a movie to see its settings.' if entries else 'Add a batch to queue your first movie.'
        )
        self.summary.setText(
            'Unable to load render history. See details below.'
            if history.error
            else f'{sum(r["state"] == "Queued" for r in entries)} queued    ·    '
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
                            else THEMES[item['settings']['theme']]
                        )
                    )
                self.table.setItem(i, j, cell)
        if entries and self.table.currentRow() < 0:
            self.table.selectRow(0)
        self.describe()

    def retry(self):
        item = self.selected()
        if item:
            self.window.production.retry_rows([item])

    def retry_all(self):
        self.window.production.retry_rows(
            [r for r in self.window.production.journal.rows if r['state'] in ('Failed', 'Interrupted')]
        )

    def cancel(self):
        item = self.selected()
        if item and item['state'] == 'Queued':
            item['state'] = 'Cancelled'
            self.window.production.persist_jobs(item)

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
    def __init__(self, window, clips, movie=None, preview=False, clip_index=None):
        super().__init__(window)
        self.window = window
        self.clips = clips
        if preview:
            clip_index = window.playlist.index + 1
        self.indices = [clip_index] if clip_index is not None else range(1, len(clips) + 1)
        self.hidden = {
            i
            for i, clip in zip(self.indices, clips)
            if clip.enabled and window.queue.isRowHidden(i - 1)
        }
        self.cut = ''
        if clip_index is not None:
            parts = [f'Clip {clip_index:02d}', clips[0].map or 'No map']
            if window.playlist.rec:
                info = window.playlist.rec.info
                parts.extend([info['title'], f'Ticks {info["start"]}–{info["end"]}'])
            if self.hidden:
                parts.append('Hidden by playlist search')
            self.cut = '   ·   '.join(parts)
        self.settings = window.workspace.options.copy()
        self.preview = preview
        self.jobs = []
        self.cancelled = None
        self.setWindowTitle('Final preview' if preview else 'Render preflight')
        resize_for_screen(self, 780, 540)
        box = QVBoxLayout(self)
        self.mode = QComboBox()
        self.mode.addItems([JOINED, SEPARATE, GROUPED])
        self.folder = QLineEdit(
            str(movie.parent if movie else Path(self.settings['folder'] or window.workspace.folder))
        )
        self.extension = config.suffix(self.settings)
        self.template = QLineEdit(movie.name if movie else 'surf' + self.extension)
        self.outputs = {
            JOINED: (self.folder.text(), self.template.text()),
            SEPARATE: (None, '{index:03d} - {trick} - {player}' + self.extension),
            GROUPED: (None, '{index:02d} - {map}' + self.extension),
        }
        self.last_mode = None
        form = QFormLayout()
        if not preview:
            form.addRow('Output', self.mode)
            form.addRow('Folder', row(self.folder, button('Browse…', self.browse)))
            form.addRow('Filename', self.template)
            box.addLayout(form)
        self.description = label('', 'muted')
        self.description.setWordWrap(True)
        self.description.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        box.addWidget(self.description)
        self.summary = label('', 'ice')
        self.summary.setWordWrap(True)
        self.summary.setMinimumHeight(3 * self.summary.fontMetrics().lineSpacing() + 4)
        box.addWidget(self.summary)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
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
        self.mode_changed(JOINED)
        self.check()

    def browse(self):
        name = QFileDialog.getExistingDirectory(self, 'Output folder', self.folder.text())
        if name:
            self.folder.setText(name)

    def mode_changed(self, mode):
        if self.last_mode is not None:
            self.outputs[self.last_mode] = (self.folder.text(), self.template.text())
        self.last_mode = mode
        folder, template = self.outputs[mode]
        if folder is not None:
            self.folder.setText(folder)
        self.template.setText(template)
        description = self.cut or {
            JOINED: 'One movie in playlist order. Repeated cuts are retained.',
            SEPARATE: 'One movie for every enabled occurrence.',
            GROUPED: 'One movie per map, ordered by first appearance. Cuts stay in order within each map.',
        }[mode]
        if self.hidden and not self.cut:
            noun = 'clip' if len(self.hidden) == 1 else 'clips'
            description += f' Includes {len(self.hidden)} enabled {noun} hidden by playlist search.'
        if mode != JOINED:
            description += ' Use {index:03d}, {map}, {trick}, {player} or {file}.'
        self.description.setText(description)
        self.description.setToolTip(description)
        self.invalidate()

    def dismiss(self, *_):
        self.cleanup()
        self.window.production.dismiss_preflight(self)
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
        self.details.clear()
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
        clips, opts, indices = self.clips, self.settings, self.indices
        empty_folder = not self.folder.text().strip()
        inspector = self.window.playlist.inspections

        def inspect(_):
            jobs, errors = plan(clips, opts, mode, folder, name, inspector, cancel, indices=indices)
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
            if not self.preview and self.window.production.journal.error:
                errors.append(self.window.production.journal.error)
            reserved = {
                str(Path(r['movie']).absolute()).casefold()
                for r in self.window.production.journal.rows
                if r['state'] in ('Queued', 'Running', 'Checking')
            }
            for job in jobs:
                if str(job.movie).casefold() in reserved:
                    errors.append(f'Already queued — {job.movie.name}')
            frames = sum(j.frames for j in jobs)
            fps = opts['fps']
            rate = self.window.production.journal.rate(opts)
            eta = duration(frames / rate) if rate else 'after a similar job'
            changes = sum(
                a.map.casefold() != b.map.casefold() for j in jobs for a, b in zip(j.clips, j.clips[1:])
            )
            self.summary.setText(
                f'{opts["size"]}   ·   {fps} fps   ·   {opts["samples"]} samples   ·   {len(jobs)} {self.extension[1:].upper()}   ·   '
                f'{frames:,} frames   ·   {duration(frames / fps)}\n{changes} map changes   ·   {free / 2**30:.2f} GiB free   ·   '
                f'Estimated render time    {eta}'
            )
            issues = '1 issue to resolve' if len(errors) == 1 else f'{len(errors)} issues to resolve'
            lines = [issues, *errors, ''] if errors else ['Ready to render', '']
            audio = 'AAC audio' if opts.get('audio_enabled') else 'Silent'
            lines.insert(-1, f'{config.codec_text(opts)}   ·   {audio}')
            if opts.get('hdr_percent'):
                lines.insert(-1, f'Fixed HDR scale    {opts["hdr_percent"]}%')
            for j in jobs:
                lines.append(f'{j.movie.name}    {j.frames:,} frames    {duration(j.frames / fps)}')
                for i, clip in zip(j.indices, j.clips):
                    note = '   ·   Hidden by playlist search' if i in self.hidden else ''
                    lines.append(f'    Clip {i:02d}   ·   {clip.map or "No map"}{note}')
            self.details.setPlainText('\n'.join(lines))
            self.jobs = [] if errors else jobs
            self.run.setEnabled(
                bool(self.jobs) and not self.window.session.rendering and not self.window.production.batch_active
            )
            self.queue.setEnabled(bool(self.jobs))

        # A cancelled check can outlive the dialog. Its parent must stay alive.
        Worker(self.window, inspect, done, lambda _: None, lambda exc: done(([], [exc], 0))).start()

    def submit(self, start):
        if not self.jobs:
            return
        w = self.window
        if self.preview:
            w.session.queue_job(self.jobs[0].clips, self.jobs[0].movie, True, self.settings)
        else:
            try:
                added = w.production.journal.append(self.jobs)
            except (ValueError, OSError) as exc:
                self.details.setPlainText(str(exc))
                return
            w.jobs_page.refresh()
            if start:
                w.production.run_rows(added)
            else:
                w.page(5)
                w.message(f'Queued {len(added)} output(s).')
        self.accept()


class ProductionController:
    """Serialize preflight, journal updates and batch retries for one editor."""

    def __init__(self, window):
        self.window = window
        self.journal = Journal(window.workspace.data_dir / 'render-queue.json')
        self.batch_active = False
        self.batch_row = None
        self.batch_waiting = []
        self.batch_cancel = None
        self.preflight_dialog = None
        self.next_row_timer = QTimer(window)
        self.next_row_timer.setSingleShot(True)
        self.next_row_timer.timeout.connect(self.start_next)

    def dismiss_preflight(self, dialog):
        if self.preflight_dialog is dialog:
            self.preflight_dialog = None

    def attach_batch_inputs(self, job):
        row = self.batch_row
        if row is not None:
            job.job_id = row['id']
            job.expected_config = row.get('config_hash')
            job.expected_inputs = self.journal.job(row).inputs

    def production_pages(self):
        window = self.window
        window.jobs_page = Jobs(window)
        window.setup_page = Setup(window)

    def batch_dialog(self):
        window = self.window
        self.preflight(deepcopy(window.playlist.clips))

    def preflight(self, clips, movie=None, preview=False, clip_index=None):
        window = self.window
        window.playlist.pause()
        if self.preflight_dialog and self.preflight_dialog.isVisible():
            self.preflight_dialog.raise_()
            return
        self.preflight_dialog = Preflight(window, clips, movie, preview, clip_index)
        self.preflight_dialog.open()

    def persist_jobs(self, row=None):
        window = self.window
        try:
            self.journal.save()
            window.jobs_page.refresh(row)
            return True
        except (OSError, ValueError) as exc:
            self.batch_active = False
            self.batch_waiting = []
            window.jobs_page.refresh(row)
            window.fail(f'Paused the queue. Could not save render history. {exc}')
            return False

    def retry_rows(self, rows):
        window = self.window
        retry = [r for r in rows if r['state'] in ('Failed', 'Interrupted', 'Cancelled')]
        if not retry:
            window.message('Choose a failed, cancelled or interrupted job.')
            return
        if self.batch_active or window.session.rendering:
            window.message('Stop the active batch before retrying.')
            return
        if not window.session.confirm_engine(
            f'Recheck and retry {len(retry)} output(s)? Existing movies will be preserved.'
        ):
            return
        for item in retry:
            item.update(state='Queued', reason='')
        if self.persist_jobs():
            self.run_rows(retry)

    def resume_queue(self):
        window = self.window
        rows = [r for r in self.journal.rows if r['state'] == 'Queued']
        if not rows:
            window.message('No queued outputs. Add a batch or retry a failed job.')
            return
        if not self.batch_active and window.session.confirm_engine(f'Run {len(rows)} queued output(s)?'):
            self.run_rows(rows)

    def run_rows(self, rows):
        window = self.window
        if self.batch_active or window.session.rendering:
            window.message('These outputs are queued. Run them after the current job.')
            return
        window.session.cancel_auto_live()
        self.batch_active = True
        self.batch_waiting = rows.copy()
        self.start_next()

    def more_jobs(self):
        return self.batch_active and any(r['state'] == 'Queued' for r in self.batch_waiting)

    def start_next(self):
        window = self.window
        # A retry may already own a row when an earlier timeout is delivered.
        if self.batch_row is not None:
            return
        if not self.more_jobs() or window.session.wait_close:
            self.batch_active = False
            self.batch_waiting = []
            window.jobs_page.update_actions()
            return
        row = self.batch_row = self.batch_waiting.pop(0)
        if row['state'] != 'Queued':
            self.batch_row = None
            self.next_row_timer.start(0)
            return
        self.batch_cancel = cancel = Event()
        self.batch_start = time.monotonic()
        row.update(state='Checking', reason='')
        if not self.persist_jobs(row):
            self.batch_cancel = None
            self.batch_row = None
            return
        window.message('Checking ' + Path(row['movie']).name + '…')

        def check(_):
            j = self.journal.job(row)
            receipt = recover_output(row, engine.DIAGNOSTICS)
            if receipt:
                return j, [], receipt
            outputs, errors = plan(
                j.clips, j.settings, JOINED, j.movie.parent, j.movie.name, window.playlist.inspections,
                cancel, indices=j.indices,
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
                window.session.queue_job(job.clips, job.movie, settings=job.settings)

        Worker(window, check, ready, lambda _: None, lambda exc: ready((None, [exc], False))).start()

    def stop_batch(self):
        window = self.window
        self.next_row_timer.stop()
        self.batch_waiting = []
        self.batch_active = False
        if self.batch_cancel:
            # Detach the cancelled scan before another batch can replace it.
            # Its eventual callback checks row identity and cancellation.
            self.batch_cancel.set()
            self.batch_cancel = None
            self.finish_batch_row(None, '')
        if self.batch_row:
            if window.session.cancel_queued_job():
                self.finish_batch_row(None, '')
            elif window.session.job and not window.session.job.live:
                window.session.stop_job()
        window.jobs_page.update_actions()

    def finish_batch_row(self, result, error, job=None, recovered=False):
        window = self.window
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
            window.fail(f'{Path(row["movie"]).name}  ·  {error.splitlines()[0].rstrip(". ")}. See Render queue.')
        if self.more_jobs():
            self.next_row_timer.start(0)
        else:
            self.batch_active = False
            self.batch_waiting = []
            window.jobs_page.update_actions()

    def export(self, all_clips):
        window = self.window
        if window.session.rendering or self.batch_active:
            window.message('Use Batch to queue another render while this one runs.')
            return
        window.playlist.pause()
        if window.playlist.change_timer.isActive():
            window.playlist.apply()
        index = None if all_clips else window.playlist.index + 1
        if index is not None and not window.playlist.clip.enabled:
            stem = window.playlist.clip.map or 'No map'
            clear = 'Clear the playlist search. ' if window.queue.isRowHidden(index - 1) else ''
            window.fail(f'Clip {index:02d} · {stem} is disabled. {clear}Check On in the playlist to render this cut.')
            return
        extension = config.suffix(window.workspace.options)
        movie = QFileDialog.getSaveFileName(
            window, 'Render a new movie', str(Path(window.workspace.options['folder'] or window.workspace.folder) / ('surf' + extension)),
            f'{config.codec_text(window.workspace.options)} (*{extension})', options=QFileDialog.Option.DontConfirmOverwrite,
        )[0]
        if not movie:
            return
        if not Path(movie).suffix:
            movie += extension
        if Path(movie).exists() or Path(movie).is_symlink() or Path(movie).suffix.lower() != extension:
            window.fail(f'Choose a new {extension} filename. Existing files are preserved.')
            return
        clips = deepcopy(window.playlist.clips if all_clips else [window.playlist.clip])
        if len(clips) == 1 and clips[0].enabled and window.session.proof_current():
            window.session.copy_movie(window.session.proof[1], Path(movie))
            return
        self.start_render(clips, Path(movie), index)

    def start_render(self, clips, movie, clip_index=None):
        self.preflight(clips, movie, clip_index=clip_index)
