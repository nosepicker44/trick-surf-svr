"""UI lifetime of a live game, completed movie or background capture."""
from copy import deepcopy
from pathlib import Path
import math
import uuid

from PySide6.QtCore import QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QMessageBox, QProgressBar, QHBoxLayout, QWidget

from tricksurf import config
from tricksurf.engine import Engine, MovieFrames, frame_count, frame_tick
from tricksurf.project import PROJECT_KEYS, review_inputs
from tricksurf.storage import file_stamp
from tricksurf.ui.pages import DATA, save_preferences
from tricksurf.ui.widgets import button, label, Worker


class Sessions:
    def session_controls(self, layout):
        self.job = self.decoder = self.proof = self.next_job = None
        self.last_private_preview = None
        self.review_pending = False
        self.live_wanted = self.pending_live = False
        self.auto_timer = QTimer(self)
        self.auto_timer.setSingleShot(True)
        self.auto_timer.timeout.connect(self.start_pending_live)
        self.wait_close = False
        self.last_image = -1
        self.progress_panel = QWidget()
        box = QHBoxLayout(self.progress_panel)
        box.setContentsMargins(0,0,0,0)
        self.phase = label('', 'caption')
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setMaximumHeight(7)
        self.counter = label('', 'muted')
        self.cancel = button('Stop',self.user_stop)
        for w in [self.phase,self.bar,self.counter,self.cancel]:
            box.addWidget(w)
        box.setStretch(1,1)
        self.progress_panel.hide()
        layout.addWidget(self.progress_panel)
        self.refresh = QTimer(self)
        self.refresh.setInterval(16)
        self.refresh.timeout.connect(self.poll)
        self.refresh.start()

    def page(self, index):
        self.pause()
        self.pages.setCurrentIndex(index)
        for n,b in enumerate(self.nav):
            b.setChecked(n == index)
        self.header_actions.setVisible(index==1)
        self.title.setText(
            [
                'Home',
                'Editor',
                'Downloads',
                'Default settings',
                'SVR settings',
                'Render queue',
                'Setup & logs',
            ][index]
        )
        if index == 5:
            self.jobs_page.refresh()
        if index == 6:
            self.setup_page.refresh()
        if index == 1:
            self.update_title()
        if index == 0:
            self.home.refresh()
        if index == 2:
            self.downloads.refresh()
        self.mode.setText('  '+('Headless' if self.options['headless'] else 'Windowed')+
                          f"\n  {self.options['fps']} fps")
        if index == 1:
            self.message('Drag to scrub    ·    Space to play    ·    ←  → to step    ·    I and O to trim')
        elif index == 3:
            self.message('Projects store movie appearance. New replay preferences stay on this computer.')
        elif index == 4:
            self.svr.describe_source()
            self.message('Output folder, review and headless mode stay on this computer.')
        else:
            self.message('')

    def remember(self, path):
        self.recents = [path] + [p for p in self.recents if p != path][:7]
        save_preferences(self)

    def settings_changed(self, values):
        before = self.options.copy()
        self.options.update(values)
        # Project settings travel with the project. Unrelated edits must not
        # silently promote a project's profile to a machine-wide default.
        self.global_options.update(
            {k: v for k, v in values.items() if k not in PROJECT_KEYS or not self.project}
        )
        if not self.demo and any(before[k] != self.options[k] for k in PROJECT_KEYS):
            self.changed()
        elif self.demo:
            self.reset_history()
        self.mode.setText('  '+('Headless' if self.options['headless'] else 'Windowed')+
                          f"\n  {self.options['fps']} fps")
        self.profile.clear()
        self.profile.update({k:str(v) for k,v in config.profile(self.options).items()})
        self.defaults.fill(values)
        self.svr.fill(values)
        self.loop.setChecked(self.options['loop'])
        if any(before[k] != self.options[k] for k in PROJECT_KEYS):
            self.apply()
        if before['auto_live'] != self.options['auto_live']:
            self.live_wanted = (
                self.setup_done and self.options['auto_live'] and not self.demo and not self.manual_offline
            )
            if not self.live_wanted:
                self.pending_live = False
            elif not self.decoder:
                self.schedule_live()
        if (
            self.job
            and self.job.live
            and not self.manual_offline
            and any(before[k] != self.options[k] for k in config.RESTART)
        ):
            self.live_wanted = self.pending_live = True
            self.stop_job()
        self.message('Settings applied. Save the project to keep these edits.' if self.dirty else 'Settings saved.')
        save_preferences(self)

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

    def signature(self, clip=None, settings=None):
        clip = clip or self.clip
        options = settings or self.options
        file = clip.file
        return (
            clip.map,
            file,
            dict(clip.options),
            review_inputs(file),
            config.movie_settings(options),
        )

    def stop_review(self):
        if self.decoder:
            self.decoder.close()
            self.decoder = None
            self.view.encoded = False
            self.view.picture = None
            self.view.update()
        self.output_position.hide()
        self.final_btn.setText('Final preview')

    def proof_current(self):
        return bool(self.proof and self.proof[0] == self.signature() and self.proof[2]
                    and self.proof[2] == file_stamp(self.proof[1]))

    def review(self):
        self.stop_review()
        self.map_toggle.setChecked(False)
        self.view.overhead = False
        self.view.encoded = True
        self.last_image = -1
        self.decoder = MovieFrames(self.proof[1])
        self.output_position.setRange(0, frame_count(self.rec, self.options['fps']) - 1)
        self.output_position.show()
        self.final_btn.setText('Exit review')
        self.seek_frame(0)
        self.message('Reviewing encoded frames. Scrub inside the cut or choose Exit review to return to the source.')

    def seek_frame(self, value):
        if self.decoder and self.rec:
            self.pause()
            ms = value*1000/self.options['fps']
            self.display(self.rec.at_ms(ms),milliseconds=ms)

    def final_preview(self):
        self.pause()
        if self.change_timer.isActive():
            self.apply()
        if self.decoder:
            self.stop_review()
            self.seek(self.tick)
            self.scene_label.setText(self.draft_label)
        elif self.proof_current():
            if self.job and self.job.live:
                # Don't allow a late D3D readback to overwrite a decoded frame.
                self.review_pending = True
                self.stop_job()
                self.final_btn.setEnabled(False)
                self.render_all.setEnabled(False)
                self.render_clip.setEnabled(False)
            else:
                self.review()
        elif self.rec and self.rec.valid:
            path = DATA/'preview'/f'svr-preview-{uuid.uuid4().hex}{config.suffix(self.options)}'
            try:
                path.parent.mkdir(parents=True,exist_ok=True)
            except OSError as e:
                self.fail(e)
                return
            self.preflight([deepcopy(self.clip)], path, True)
        else:
            self.fail('Choose a valid recording and cut before rendering a preview.')

    def confirm_engine(self, action):
        mode = 'headless' if self.options['headless'] else 'windowed'
        msg = QMessageBox(self)
        msg.setWindowTitle('Counter-Strike: Source')
        msg.setText(action)
        msg.setInformativeText(f'SVR will install the required maps and replay camera, then run CS:S in {mode} mode. '
                               'Keep Steam running and close other CS:S sessions.')
        msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
        msg.setDefaultButton(QMessageBox.StandardButton.Yes)
        return msg.exec()==QMessageBox.StandardButton.Yes

    def schedule_live(self):
        # Only actual opens and map changes arm automatic startup. The built-in
        # placeholder, normal scrubs and per-tick edits never launch a process.
        if (
            self.setup_done
            and not self.manual_offline
            and self.live_wanted
            and not self.decoder
            and not self.demo
            and not self.rendering
            and not self.batch_active
        ):
            self.pending_live = True
            self.auto_timer.start(250)

    def start_pending_live(self):
        if (
            not self.pending_live
            or self.wait_close
            or self.next_job
            or self.review_pending
            or self.manual_offline
            or not self.setup_done
            or self.batch_active
        ):
            return
        if self.job and self.job.cancel.is_set():
            return  # The closing session will pick up the latest selection.
        self.pending_live = False
        if (self.live_wanted and self.clip.map and self.rec and self.rec.valid
                and not self.job and not self.rendering and not self.decoder):
            self.begin_job([deepcopy(self.clip)],None)

    def live(self):
        if self.batch_active or self.rendering:
            self.message('Finish the active render before connecting to CS:S.')
            return
        if self.job:
            if self.job.live:
                self.user_stop()
            return
        if self.change_timer.isActive():
            self.apply()
        if not self.rec or not self.rec.valid:
            self.fail('Select a playable clip first.')
            return
        if not self.setup_done:
            if not self.confirm_engine('Connect Live CS:S for this recording?'):
                return
            self.choose_start(True, connect=False)
        self.manual_offline = False
        self.live_wanted = True
        self.pending_live = False
        self.begin_job([deepcopy(self.clip)],None)

    def user_stop(self):
        if self.copy_cancel:
            self.copy_cancel.set()
            self.cancel.setEnabled(False)
            return
        if self.batch_active:
            self.stop_batch()
        if self.wait_for_live:
            self.pause()
        if self.job and self.job.live:
            self.manual_offline = True
        self.next_job = None
        self.review_pending = False
        self.pending_live = self.live_wanted = False
        self.auto_timer.stop()
        self.stop_job()

    def stop_job(self):
        if self.job:
            self.job.cancel.set()
            self.cancel.setEnabled(False)
            self.live_btn.setEnabled(False)
            self.phase.setText('Closing CS:S…')
            self.progress_panel.show()

    def queue_job(self, clips, movie, preview=False, settings=None):
        self.pending_live = False
        settings = (settings or self.options).copy()
        if self.job and self.job.live:
            self.next_job = (clips, movie, preview, self.signature(clips[0], settings), settings)
            self.stop_job()
            self.render_all.setEnabled(False)
            self.render_clip.setEnabled(False)
            self.final_btn.setEnabled(False)
        elif not self.job:
            self.begin_job(clips, movie, preview, settings=settings)

    def begin_job(self, clips, movie, preview=False, queued_signature=None, settings=None):
        if movie is not None:
            self.pause()
        self.stop_review()
        self.auto_timer.stop()
        self.pending_live = False
        self.job = job = Engine(clips, settings or self.options, movie)
        if self.batch_row and not job.live and not preview:
            job.job_id = self.batch_row['id']
            job.expected_config = self.batch_row.get('config_hash')
            job.expected_inputs = self.journal.job(self.batch_row).inputs
        self.fades.setVisible(job.live)
        self.rendering = not job.live
        signature = (queued_signature or self.signature(clips[0], settings)) if len(clips) == 1 else None
        self.progress_panel.show()
        self.cancel.setEnabled(True)
        self.phase.setText('Preparing session…')
        self.bar.setRange(0,0)
        self.message('')
        self.counter.clear()
        self.render_all.setEnabled(job.live)
        self.render_clip.setEnabled(job.live)
        self.live_btn.setEnabled(job.live)
        self.final_btn.setEnabled(job.live)
        self.live_btn.setText('Stop CS:S' if job.live else 'Live CS:S')
        self.last_image = -1
        if job.live:
            self.view.overhead = False
            self.map_toggle.setChecked(False)
            self.scene_label.setText('Starting CS:S…')
            self.send_pose()
        else:
            self.open_movie.hide()

        def finished(result=None, error=''):
            self.job = None
            self.fades.hide()
            self.rendering = False
            self.progress_panel.hide()
            self.view.picture = None
            self.view.update()
            self.live_btn.setText('Live CS:S')
            for b in [self.live_btn,self.render_clip,self.render_all,self.final_btn]:
                b.setEnabled(True)
            self.scene_label.setText(self.draft_label)
            if error:
                if job.live and self.wait_for_live and not self.pending_live:
                    self.pause()
                self.fail(error)
            elif result:
                if signature:
                    self.proof = (signature, result, file_stamp(result))
                    if (
                        self.proof_current()
                        and self.rec
                        and (preview or (self.options['auto_review'] and not self.more_jobs()))
                    ):
                        self.review()
                if not preview:
                    self.movie = result
                    self.open_movie.show()
                    self.remember(result)
                    self.message('Saved '+str(result))
                else:
                    if self.proof_current():
                        self.message('Final preview ready. Render clip saves this movie without a second capture.')
                    else:
                        self.message('The preview finished for a different cut. Return to that clip to review it.')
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
                self.message('CS:S session closed.' if job.live else 'Render cancelled.')
            if not job.live and not preview and self.batch_row:
                self.finish_batch_row(result, error, job)
            if self.wait_close:
                self.wait_close = False
                QTimer.singleShot(0,self.close)
            elif self.review_pending:
                self.review_pending = False
                if not error and self.proof_current():
                    self.review()
            elif self.next_job:
                pending, self.next_job = self.next_job, None
                if not error:
                    self.begin_job(*pending)
                elif self.batch_row:
                    self.finish_batch_row(None, error)
            elif self.pending_live:
                self.auto_timer.start(100)

        Worker(self,job.run,finished,self.phase.setText,lambda error:finished(error=error)).start()

    def send_pose(self, milliseconds=None):
        if self.job and self.job.live and self.rec and self.view.pose and self.clip.map == self.job.clips[0].map:
            if not self.job.cancel.is_set():
                self.job.seek(self.rec, self.tick, self.options, milliseconds, self.fades.isChecked())
        if self.decoder and self.rec:
            if not self.rec.start <= self.tick <= self.rec.end:
                self.stop_review()
                self.scene_label.setText(self.draft_label)
                return
            if milliseconds is None:
                milliseconds = self.rec.time_at(self.tick)
            frame = max(
                0,
                min(
                    self.output_position.maximum(),
                    math.floor(milliseconds * self.options['fps'] / 1000 + 1e-8),
                ),
            )
            if frame != self.last_image:
                self.scene_label.setText(f'Seeking frame {frame}…')
            elif self.last_image >= 0:
                self.scene_label.setText(f'Frame {frame}  ·  Tick {int(self.tick)}')
            self.output_position.blockSignals(True)
            self.output_position.setValue(frame)
            self.output_position.blockSignals(False)
            self.decoder.seek(frame, self.timer.isActive())

    def poll(self):
        if self.decoder:
            if self.decoder.error:
                self.fail(self.decoder.error)
                self.stop_review()
                self.scene_label.setText(self.draft_label)
            elif self.decoder.image:
                n,w,h,stride,data = self.decoder.image
                if n != self.last_image and (n == self.decoder.target or self.timer.isActive()):
                    self.view.picture = QImage(data, w, h, stride, QImage.Format.Format_RGB32).copy()
                    tick = frame_tick(self.rec, n, self.options)
                    self.scene_label.setText(f'Frame {n}  ·  Tick {int(tick)}')
                    self.view.update()
                    self.last_image = n
        job = self.job
        if not job:
            return
        if job.live and job.image and not job.cancel.is_set() and self.rec:
            n, request, w,h,data,tick = job.image
            if n!=self.last_image:
                self.last_image = n
                self.view.picture = QImage(data,w,h,w*4,QImage.Format.Format_RGB32).copy()
                self.view.update()
                self.scene_label.setText(f'Live SVR   ·   Tick {int(tick)}')
                self.progress_panel.hide()
                if self.wait_for_live and request == job.seq and self.clip.map == job.clips[0].map:
                    self.wait_for_live = False
                    self.message(f'Playing clip {self.index + 1} of {len(self.clips)}  ·  {self.clip.map}')
                    self.play()
        if job.total:
            self.bar.setRange(0,job.total)
            self.bar.setValue(job.frame)
            eta = max(0, round((job.total-job.frame)/job.rate)) if job.rate>0 else None
            text = f'{job.frame/job.total:.0%}   ·   {job.frame:,} / {job.total:,} frames'
            if eta is not None:
                text += f'   ·   {job.rate:.1f} fps   ·   {eta//60}:{eta%60:02d} left'
            self.counter.setText(text)
