"""UI lifetime of a live game, completed movie or background capture."""
from copy import deepcopy
import math
import uuid
from threading import Event

from PySide6.QtCore import QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QMessageBox, QProgressBar, QHBoxLayout, QWidget

from tricksurf import config
from tricksurf.engine import Engine, MovieFrames, frame_count, frame_tick
from tricksurf.project import publish_copy, review_inputs
from tricksurf.storage import file_stamp
from tricksurf.ui.pages import DATA
from tricksurf.ui.widgets import button, label, Worker


class SessionController:
    """Own live capture, encoded review, movie copy and pending handoffs."""

    def __init__(self, window):
        self.window = window
        self.job = self.decoder = self.proof = self.next_job = None
        self.last_private_preview = self.copy_cancel = self.movie = None
        self.review_pending = self.wait_close = False
        self.live_wanted = self.pending_live = self.manual_offline = False
        self.last_image = -1
        self.auto_timer = QTimer(window)
        self.auto_timer.setSingleShot(True)
        self.auto_timer.timeout.connect(self.start_pending_live)

    @property
    def setup_done(self):
        return self.window.workspace.options['setup_done']

    @property
    def rendering(self):
        return self.copy_cancel is not None or self.next_job is not None or (
            self.job is not None and not self.job.live
        )

    def cancel_auto_live(self):
        self.pending_live = False
        self.auto_timer.stop()

    def open_document(self, recovery=False):
        self.cancel_auto_live()
        self.review_pending = False
        self.stop_review()
        self.manual_offline = recovery
        self.live_wanted = self.setup_done and not recovery and self.window.workspace.options['auto_live']

    def restart_live(self):
        if self.job and self.job.live:
            self.pending_live = self.live_wanted and not self.manual_offline
            self.stop_job()
            self.window.view.picture = None

    def settings_changed(self, before):
        workspace = self.window.workspace
        options = workspace.options
        if before['auto_live'] != options['auto_live']:
            self.live_wanted = (
                self.setup_done and options['auto_live'] and not workspace.demo and not self.manual_offline
            )
            if self.live_wanted:
                self.schedule_live()
            else:
                self.cancel_auto_live()
        if self.manual_offline or any(before[k] != options[k] for k in config.RESTART):
            self.restart_live()

    def prepare_clip(self, clip, selected):
        workspace = self.window.workspace
        if selected and self.setup_done and not self.manual_offline and not workspace.demo:
            self.live_wanted = self.live_wanted or workspace.options['auto_live']
        if self.decoder and not self.proof_current():
            self.stop_review()
        if self.job and self.job.live and clip.map != self.job.clips[0].map:
            self.restart_live()

    def request_close(self):
        self.wait_close = True
        self.window.production.stop_batch()
        self.next_job = None
        self.review_pending = False
        self.stop_job()

    def shutdown(self):
        self.cancel_auto_live()
        self.refresh.stop()
        if self.copy_cancel:
            self.copy_cancel.set()
        self.stop_review()

    def cancel_queued_job(self):
        if self.next_job is None:
            return False
        self.next_job = None
        return True

    def session_controls(self, layout):
        window = self.window
        window.progress_panel = QWidget()
        box = QHBoxLayout(window.progress_panel)
        box.setContentsMargins(0,0,0,0)
        window.phase = label('', 'caption')
        window.bar = QProgressBar()
        window.bar.setTextVisible(False)
        window.bar.setMaximumHeight(7)
        window.counter = label('', 'muted')
        window.cancel = button('Stop',self.user_stop)
        for w in [window.phase,window.bar,window.counter,window.cancel]:
            box.addWidget(w)
        box.setStretch(1,1)
        window.progress_panel.hide()
        layout.addWidget(window.progress_panel)
        self.refresh = QTimer(window)
        self.refresh.setInterval(16)
        self.refresh.timeout.connect(self.poll)
        self.refresh.start()

    def signature(self, clip=None, settings=None):
        window = self.window
        clip = clip or window.playlist.clip
        options = settings or window.workspace.options
        file = clip.file
        return (
            clip.map,
            file,
            dict(clip.options),
            review_inputs(file),
            config.movie_settings(options),
        )

    def stop_review(self):
        window = self.window
        if self.decoder:
            self.decoder.close()
            self.decoder = None
            window.view.encoded = False
            window.view.picture = None
            window.map_mode.show()
            window.scene_label.setText(window.playlist.draft_label)
            if window.status.text() == self.REVIEW_HINT:
                window.message('')
            window.view.update()
        window.output_position.hide()
        window.final_btn.setText('Final preview')

    def proof_current(self):
        return bool(self.proof and self.proof[0] == self.signature() and self.proof[2]
                    and self.proof[2] == file_stamp(self.proof[1]))

    REVIEW_HINT = 'Reviewing encoded frames. Scrub inside the cut or choose Exit review to return to the source.'

    def review(self):
        window = self.window
        self.stop_review()
        window.map_mode.hide()
        window.view.encoded = True
        self.last_image = -1
        self.decoder = MovieFrames(self.proof[1])
        window.output_position.setRange(0, frame_count(window.playlist.rec, window.workspace.options['fps']) - 1)
        window.output_position.show()
        window.final_btn.setText('Exit review')
        self.seek_frame(0)
        window.message(self.REVIEW_HINT)

    def seek_frame(self, value):
        window = self.window
        if self.decoder and window.playlist.rec:
            window.playlist.pause()
            ms = value*1000/window.workspace.options['fps']
            window.playlist.display(window.playlist.rec.at_ms(ms),milliseconds=ms)

    def final_preview(self):
        window = self.window
        window.playlist.pause()
        if window.playlist.change_timer.isActive():
            window.playlist.apply()
        if self.decoder:
            self.stop_review()
            window.playlist.seek(window.playlist.tick)
        elif window.playlist.clip and not window.playlist.clip.enabled:
            window.fail(f'Clip {window.playlist.index + 1:02d} is disabled. Check On in the playlist to preview it.')
        elif self.proof_current():
            if self.job and self.job.live:
                # Don't allow a late D3D readback to overwrite a decoded frame.
                self.review_pending = True
                self.stop_job()
                window.final_btn.setEnabled(False)
                window.render_all.setEnabled(False)
                window.render_clip.setEnabled(False)
            else:
                self.review()
        elif window.playlist.rec and window.playlist.rec.valid:
            path = DATA/'preview'/f'svr-preview-{uuid.uuid4().hex}{config.suffix(window.workspace.options)}'
            try:
                path.parent.mkdir(parents=True,exist_ok=True)
            except OSError as e:
                window.fail(e)
                return
            window.production.preflight([deepcopy(window.playlist.clip)], path, True)
        else:
            window.fail('Choose a valid recording and cut before rendering a preview.')

    def confirm_engine(self, action):
        window = self.window
        mode = 'headless' if window.workspace.options['headless'] else 'windowed'
        msg = QMessageBox(window)
        msg.setWindowTitle('Counter-Strike: Source')
        msg.setText(action)
        msg.setInformativeText(f'SVR will install the required maps and replay camera, then run CS:S in {mode} mode. '
                               'Keep Steam running and close other CS:S sessions.')
        msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
        msg.setDefaultButton(QMessageBox.StandardButton.Yes)
        return msg.exec()==QMessageBox.StandardButton.Yes

    def schedule_live(self):
        window = self.window
        # Only actual opens and map changes arm automatic startup. The built-in
        # placeholder, normal scrubs and per-tick edits never launch a process.
        if (
            self.setup_done
            and not self.manual_offline
            and self.live_wanted
            and not self.decoder
            and not window.workspace.demo
            and not self.rendering
            and not window.production.batch_active
        ):
            self.pending_live = True
            self.auto_timer.start(250)

    def start_pending_live(self):
        window = self.window
        if (
            not self.pending_live
            or self.wait_close
            or self.next_job
            or self.review_pending
            or self.manual_offline
            or not self.setup_done
            or window.production.batch_active
        ):
            return
        if self.job and self.job.cancel.is_set():
            return  # The closing session will pick up the latest selection.
        self.pending_live = False
        if (self.live_wanted and window.playlist.clip.map and window.playlist.rec and window.playlist.rec.valid
                and not self.job and not self.rendering and not self.decoder):
            self.begin_job([deepcopy(window.playlist.clip)],None)

    def live(self):
        window = self.window
        if window.production.batch_active or self.rendering:
            window.message('Finish the active render before connecting to CS:S.')
            return
        if self.job:
            if self.job.live:
                self.user_stop()
            return
        if window.playlist.change_timer.isActive():
            window.playlist.apply()
        if not window.playlist.rec or not window.playlist.rec.valid:
            window.fail('Select a playable clip first.')
            return
        if not self.setup_done:
            if not self.confirm_engine('Connect Live CS:S for this recording?'):
                return
            self.choose_start(True, connect=False)
        self.manual_offline = False
        self.live_wanted = True
        self.pending_live = False
        self.begin_job([deepcopy(window.playlist.clip)],None)

    def user_stop(self):
        window = self.window
        if self.copy_cancel:
            self.copy_cancel.set()
            window.cancel.setEnabled(False)
            return
        if window.production.batch_active:
            window.production.stop_batch()
        if window.playlist.wait_for_live:
            window.playlist.pause()
        if self.job and self.job.live:
            self.manual_offline = True
        self.next_job = None
        self.review_pending = False
        self.pending_live = self.live_wanted = False
        self.auto_timer.stop()
        self.stop_job()

    def stop_job(self):
        window = self.window
        if self.job:
            self.job.cancel.set()
            window.cancel.setEnabled(False)
            window.live_btn.setEnabled(False)
            window.phase.setText('Closing CS:S…')
            window.progress_panel.show()

    def queue_job(self, clips, movie, preview=False, settings=None):
        window = self.window
        # A render supersedes a request to enter review after Live shuts down.
        self.cancel_auto_live()
        self.review_pending = False
        settings = (settings or window.workspace.options).copy()
        if self.job and self.job.live:
            self.next_job = (clips, movie, preview, self.signature(clips[0], settings), settings)
            self.stop_job()
            window.render_all.setEnabled(False)
            window.render_clip.setEnabled(False)
            window.final_btn.setEnabled(False)
        elif not self.job:
            self.begin_job(clips, movie, preview, settings=settings)

    def begin_job(self, clips, movie, preview=False, queued_signature=None, settings=None):
        window = self.window
        if movie is not None:
            window.playlist.pause()
        self.stop_review()
        self.cancel_auto_live()
        self.job = job = Engine(clips, (settings or window.workspace.options).copy(), movie)
        window.jobs_page.update_actions()
        if not job.live and not preview:
            window.production.attach_batch_inputs(job)
        window.fades.setVisible(job.live)
        signature = (queued_signature or self.signature(clips[0], settings)) if len(clips) == 1 else None
        window.progress_panel.show()
        window.cancel.setEnabled(True)
        window.phase.setText('Preparing session…')
        window.bar.setRange(0,0)
        window.message('')
        window.counter.clear()
        window.render_all.setEnabled(job.live)
        window.render_clip.setEnabled(job.live)
        window.live_btn.setEnabled(job.live)
        window.final_btn.setEnabled(job.live)
        window.live_btn.setText('Stop CS:S' if job.live else 'Live CS:S')
        self.last_image = -1
        if job.live:
            window.map_mode.hide()
            window.scene_label.setText('Starting CS:S…')
            self.send_pose()
        else:
            window.open_movie.hide()

        def finished(result=None, error=''):
            if self.job is not job:
                return
            self.job = None
            window.fades.hide()
            window.map_mode.show()
            window.progress_panel.hide()
            window.jobs_page.update_actions()
            window.view.picture = None
            window.view.update()
            window.live_btn.setText('Live CS:S')
            for b in [window.live_btn,window.render_clip,window.render_all,window.final_btn]:
                b.setEnabled(True)
            window.scene_label.setText(window.playlist.draft_label)
            if error:
                if job.live and window.playlist.wait_for_live and not self.pending_live:
                    window.playlist.pause()
                window.fail(error)
            elif result:
                if signature:
                    self.proof = (signature, result, file_stamp(result))
                    if (
                        self.proof_current()
                        and window.playlist.rec
                        and (preview or (window.workspace.options['auto_review'] and not window.production.more_jobs()))
                    ):
                        self.review()
                if not preview:
                    self.movie = result
                    window.open_movie.show()
                    window.workspace.remember(result)
                    window.message('Saved '+str(result))
                else:
                    if self.proof_current():
                        window.message('Final preview ready. Render clip saves this movie without a second capture.')
                    else:
                        window.message('The preview finished for a different cut. Return to that clip to review it.')
                    # A sibling preview may still be open in another window,
                    # or be the only completed movie from a crashed instance.
                    if self.last_private_preview:
                        old, stamp = self.last_private_preview
                        if old != result and stamp and stamp == file_stamp(old) and not old.is_symlink():
                            try:
                                old.unlink()
                            except OSError:
                                pass
                    self.last_private_preview = (result, file_stamp(result))
            else:
                window.message('CS:S session closed.' if job.live else 'Render cancelled.')
            if not job.live and not preview and window.production.batch_row:
                window.production.finish_batch_row(result, error, job)
            if self.wait_close:
                self.wait_close = False
                QTimer.singleShot(0,window.close)
            elif self.review_pending:
                self.review_pending = False
                if not error and self.proof_current():
                    self.review()
            elif self.next_job:
                pending, self.next_job = self.next_job, None
                if not error:
                    self.begin_job(*pending)
                elif window.production.batch_row:
                    window.production.finish_batch_row(None, error)
            elif self.pending_live:
                self.auto_timer.start(100)

        Worker(window,job.run,finished,window.phase.setText,lambda error:finished(error=error)).start()

    def send_pose(self, milliseconds=None):
        window = self.window
        if self.job and self.job.live and window.playlist.rec and window.view.pose and window.playlist.clip.map == self.job.clips[0].map:
            if not self.job.cancel.is_set():
                self.job.seek(window.playlist.rec, window.playlist.tick, window.workspace.options, milliseconds, window.fades.isChecked())
        if self.decoder and window.playlist.rec:
            if not window.playlist.rec.start <= window.playlist.tick <= window.playlist.rec.end:
                self.stop_review()
                return
            if milliseconds is None:
                milliseconds = window.playlist.rec.time_at(window.playlist.tick)
            frame = max(
                0,
                min(
                    window.output_position.maximum(),
                    math.floor(milliseconds * window.workspace.options['fps'] / 1000 + 1e-8),
                ),
            )
            if frame != self.last_image:
                window.scene_label.setText(f'Seeking frame {frame}…')
            elif self.last_image >= 0:
                window.scene_label.setText(f'Frame {frame}  ·  Tick {int(window.playlist.tick)}')
            window.output_position.blockSignals(True)
            window.output_position.setValue(frame)
            window.output_position.blockSignals(False)
            self.decoder.seek(frame, window.playlist.timer.isActive())

    def poll(self):
        window = self.window
        if self.decoder:
            if self.decoder.error:
                window.fail(self.decoder.error)
                self.stop_review()
            elif self.decoder.image:
                n,w,h,stride,data = self.decoder.image
                if n != self.last_image and (n == self.decoder.target or window.playlist.timer.isActive()):
                    window.view.picture = QImage(data, w, h, stride, QImage.Format.Format_RGB32).copy()
                    tick = frame_tick(window.playlist.rec, n, window.workspace.options)
                    window.scene_label.setText(f'Frame {n}  ·  Tick {int(tick)}')
                    window.view.update()
                    self.last_image = n
        job = self.job
        if not job:
            return
        if job.live and job.image and not job.cancel.is_set() and window.playlist.rec:
            n, request, w,h,data,tick = job.image
            if n!=self.last_image:
                self.last_image = n
                window.view.picture = QImage(data,w,h,w*4,QImage.Format.Format_RGB32).copy()
                window.view.update()
                window.scene_label.setText(f'Live SVR   ·   Tick {int(tick)}')
                window.progress_panel.hide()
                if request == job.seq:
                    window.playlist.live_frame_ready(job.clips[0].map)
        if job.total:
            window.bar.setRange(0,job.total)
            window.bar.setValue(job.frame)
            eta = max(0, round((job.total-job.frame)/job.rate)) if job.rate>0 else None
            text = f'{job.frame/job.total:.0%}   ·   {job.frame:,} / {job.total:,} frames'
            if eta is not None:
                text += f'   ·   {job.rate:.1f} fps   ·   {eta//60}:{eta%60:02d} left'
            window.counter.setText(text)

    def copy_movie(self, source, destination):
        window = self.window
        window.render_clip.setEnabled(False)
        window.render_all.setEnabled(False)
        window.message('Saving the reviewed movie…')
        window.final_btn.setEnabled(False)
        window.live_btn.setEnabled(False)
        self.copy_cancel = cancel = Event()
        window.jobs_page.update_actions()
        expected = self.proof[2] if self.proof and self.proof[1] == source else None
        window.progress_panel.show()
        window.phase.setText('Copying reviewed movie…')
        window.cancel.setEnabled(True)
        window.bar.setRange(0, 0)
        window.counter.clear()

        def copy(report):
            return publish_copy(source, destination, cancel, expected, report)

        def done(published, error=None):
            self.copy_cancel = None
            window.progress_panel.hide()
            window.jobs_page.update_actions()
            window.final_btn.setEnabled(True)
            window.live_btn.setEnabled(True)
            window.render_clip.setEnabled(True)
            window.render_all.setEnabled(True)
            if error:
                window.fail(error)
            elif not published:
                window.message('Export cancelled.')
            else:
                self.movie = destination
                window.open_movie.show()
                window.workspace.remember(destination)
                window.message('Saved '+str(destination))

        Worker(window, copy, done, window.phase.setText, lambda err: done(None, err)).start()

    def choose_start(self, live, connect=True):
        window = self.window
        if window.production.batch_active or self.rendering:
            window.fail('Wait for this render to finish first.')
            return
        window.workspace.save_startup_mode(live)
        self.manual_offline = not live
        self.live_wanted = live
        if not live:
            self.cancel_auto_live()
            if self.job and self.job.live:
                self.stop_job()
        if connect:
            window.page(1 if live or not window.workspace.demo else 0)
            if live and not self.job:
                self.live()
