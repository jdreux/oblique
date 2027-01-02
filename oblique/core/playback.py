"""Playing a patch's audio out on its own thread, and telling how far playback has got."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

import sounddevice as sd

from oblique.core.errors import ObliqueError
from oblique.core.logger import debug, error, info, warning
from oblique.core.runner import AudioClock, FrameRunner, Hold, LiveClock
from oblique.inputs.audio import devices
from oblique.inputs.audio.core.base_audio_input import BaseAudioInput

devices.guard_exit(sd)

_MAX_FAILURES = 10  # chunks in a row that cannot be written before playback gives up
_MAX_MOVES = 3  # to another output, without a chunk going out in between
_HUNG_SECONDS = 3.0  # a write that takes this long is to a device that is gone
_NOTHING_HEARD_YET = -1.0  # seconds of audio: before anything, whatever the latency turns out to be


def output_device_name() -> str | None:
    """The name of the sound output that playback uses, or ``None`` without one."""
    try:
        with devices.lock:
            return str(sd.query_devices(kind="output")["name"])
    except Exception:
        return None


def play(runner: FrameRunner, audio_input: BaseAudioInput | None) -> None:
    """
    Start *audio_input*, play it, and make *runner* follow it instead of what it plays now.

    A machine with speakers of its own (``heard_elsewhere``) is followed without being played.
    A file then keeps the time, from 0. With ``None`` the sound stops and time runs on. In a show that stands
    still it is heard once that goes on. If the input cannot be started, that is raised and nothing has changed.
    """
    if audio_input is not None and not audio_input.is_started:
        audio_input.start()
    if runner.playback is not None:
        runner.playback.stop()
        runner.playback = None
    runner.source = audio_input
    plays = audio_input is not None and not getattr(getattr(audio_input, "source", None), "heard_elsewhere", False)
    if runner.hold is not None:
        runner.hold.sounded, runner.hold.ended = plays, False
        if plays and not audio_input.is_live:
            seek(runner, 0.0)
    elif plays:
        _play_from(runner, audio_input, 0.0)


def seek(runner: FrameRunner, t: float) -> None:
    """Go to *t* seconds of the track, or of patch time without one. The frame after this is at *t*.

    A track that had ended plays again. Raises :class:`~oblique.core.errors.ObliqueError` when the
    sound comes from a device, which has no other time than now.
    """
    source, player = runner.source, runner.playback
    if source is not None and source.is_live:
        message = "The sound comes from a device, so there is no track to move in."
        raise ObliqueError("USAGE_ERROR", message, "Start the show with a patch that plays a file.")
    if player is not None:
        player.stop()
    _put_at(runner, t)
    if (hold := runner.hold) is not None:
        hold.t, hold.ended = t, False
        hold.audio_time = t if source is None else t + runner.av_offset
        runner.redraw()
    elif player is not None and not player.lost:
        _play_from(runner, source, t)
    else:
        runner.playback = None
        runner.clock = LiveClock(runner.clock.fps, first=t)


def hold(runner: FrameRunner) -> None:
    """Stand still: the sound stops, and the last frame stays until :func:`go_on`.

    Time stands with it, so what changes meanwhile, such as a value or the patch, is drawn at the same moment.
    A device is still captured.
    """
    if runner.hold is not None:
        return
    player, last = runner.playback, runner.last
    ended = player is not None and not player.lost and player.position() is None
    t, audio_time = (0.0, 0.0) if last is None else (last.frame.t, last.frame.audio_time)
    runner.hold = Hold(t, audio_time, sounded=player is not None, ended=ended)
    if player is not None:
        player.stop()
        runner.playback = None


def go_on(runner: FrameRunner) -> None:
    """Go on from where :func:`hold` stopped. An output that was lost is tried again."""
    held, runner.hold = runner.hold, None
    if held is None:
        return
    source = runner.source
    runner.clock = LiveClock(runner.clock.fps, first=held.t)
    live = source is not None and source.is_live
    if not live:
        _put_at(runner, held.t)
    if held.sounded and not held.ended and source is not None:
        _play_from(runner, source, 0.0 if live else held.t)


def _put_at(runner: FrameRunner, t: float) -> None:
    """Move the cursor of the track, if there is one."""
    if runner.source is not None:
        runner.source.advance_to(t)
        runner.source = runner.source  # what is heard may go back once


def _play_from(runner: FrameRunner, audio_input: BaseAudioInput, start: float) -> None:
    drawn_before = runner.last  # at times that say nothing about this playback
    player = runner.playback = AudioPlayback(audio_input, start=start)
    if not audio_input.is_live:
        runner.clock = AudioClock(player.position, runner.clock.fps, first=start)

        def silent(position: float) -> None:
            """No output is left: real time keeps the time from here."""
            if runner.playback is player:
                last = runner.last.frame.t if runner.last is not drawn_before else 0.0
                runner.clock = LiveClock(runner.clock.fps, first=max(position, last))

        player.on_silent = silent
    player.start()


class AudioPlayback:
    """
    Sends the chunks of *audio_input* to the default sound card, from :meth:`start` to :meth:`stop`,
    the end of the input or a failure of the sound card. *start* is where in the audio its cursor is,
    in seconds.

    The input should be started. It learns of each chunk through ``played()`` once it is out.

    When the output device is lost, playback moves to the default output. Without one it ends,
    :attr:`lost` is True and :attr:`on_silent` is called with the position it had reached.
    """

    def __init__(
        self, audio_input: BaseAudioInput, now: Callable[[], float] = time.perf_counter, start: float = 0.0
    ) -> None:
        self.audio_input = audio_input
        self._start = start
        self._now = now
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._over = False
        self.latency = 0.0  # seconds from handing audio to the sound card to hearing it, once open
        # Seconds handed to the sound card, the length of the last chunk, and when it went out.
        self._anchor: tuple[float, float, float] | None = None
        self.on_silent: Callable[[float], None] | None = None
        self._silent = False  # no output is left
        self._moving: tuple[float, float] | None = None  # position and time at which the output went
        self._writing_since: float | None = None
        self._stream_open: sd.OutputStream | None = None
        self._pause = threading.Event()
        self._closed = threading.Event()  # no stream is open
        self._closed.set()
        self._ending = threading.Lock()  # a stream is not closed, which frees it, while it is aborted
        self._aborted = False  # the open stream

    @property
    def lost(self) -> bool:
        """Whether the output is gone, for now or for good."""
        return self._silent or self._moving is not None

    @property
    def healthy(self) -> bool:
        """Whether an interruption would be heard: not that of a live input whose device is gone."""
        source = getattr(self.audio_input, "source", None)
        return not (getattr(self.audio_input, "is_live", False) and getattr(source, "lost", False))

    def suspend(self) -> bool:
        self._pause.set()
        if self._closed.wait(0.5):
            return True
        self._abort()  # a write that hangs
        return self._closed.wait(0.5)

    def resume(self) -> None:
        self._pause.clear()

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.join(timeout=1.0)
        if self._thread.is_alive():
            self._abort()  # a write that hangs
            self.join(timeout=1.0)

    def join(self, timeout: float | None = None) -> None:
        if self._thread.is_alive():
            self._thread.join(timeout)

    def position(self) -> float | None:
        """
        Where playback is, in seconds of audio: 0 until the first chunk is out, ``None`` once over.

        It runs one chunk behind what has been handed to the sound card, so that the timeline
        already holds it, and moves on in real time between chunks, up to what has been handed out.
        """
        if self._over:
            return None
        since = self._writing_since
        if since is not None and self._moving is None and self._now() - since > _HUNG_SECONDS:
            self._begin_move()
            self._abort()
        if self._moving is not None:
            position, at = self._moving
            return position + (self._now() - at)
        return self._played_to()

    def _played_to(self) -> float:
        anchor = self._anchor
        if anchor is None:
            return self._start
        handed_out, chunk, at = anchor
        return handed_out - chunk + min(self._now() - at, chunk)

    def heard(self) -> float | None:
        """
        The audio time coming out of the speakers now, ``None`` once playback is over.

        That is what has been handed to the sound card less the stream's latency, moving on between
        chunks as :meth:`position` does. It is -1 until the first chunk is out.
        """
        if self._over:
            return None
        if self._moving is not None:
            return self.position()
        anchor = self._anchor
        if anchor is None:
            return self._start or _NOTHING_HEARD_YET
        handed_out, chunk, at = anchor
        return handed_out + min(self._now() - at, chunk) - self.latency

    def _run(self) -> None:
        devices.add(self)
        try:
            self._stream()
        except Exception as e:
            error(f"[AUDIO ERROR] Stream setup failed: {e}")
            self._go_silent()
        finally:
            self._over = True  # before the stream closes, which waits for the buffered audio
            self._close_stream(abort=self.lost or self._aborted)
            devices.remove(self)

    def _open_stream(self) -> "sd.OutputStream":
        audio_input = self.audio_input
        with devices.lock:
            stream = sd.OutputStream(
                samplerate=audio_input.sample_rate,
                channels=audio_input.num_channels,
                dtype="float32",
                blocksize=audio_input.chunk_size,
                latency="low",  # Match input latency mode
            )
            stream.__enter__()  # starts it
            self._aborted = False
            self._stream_open = stream
            self._closed.clear()
        self.latency = float(stream.latency)
        info(f"[AUDIO] Output latency: {self.latency * 1000:.1f}ms")
        return stream

    def _close_stream(self, abort: bool = False) -> None:
        with self._ending:
            stream, self._stream_open = self._stream_open, None
            if stream is not None:
                try:
                    if abort and hasattr(stream, "abort"):
                        stream.abort()
                    stream.__exit__(None, None, None)
                except Exception as exc:
                    debug(f"[AUDIO] Closing the output: {exc}")
        self._closed.set()

    def _abort(self) -> None:
        """Make a write that hangs return. Never waits, since aborting a lost device can hang too."""

        def abort() -> None:
            with self._ending:
                stream = self._stream_open
                try:
                    if stream is not None and hasattr(stream, "abort"):
                        self._aborted = True
                        stream.abort()
                except Exception as exc:
                    debug(f"[AUDIO] Aborting the output: {exc}")

        try:
            threading.Thread(target=abort, daemon=True).start()
        except RuntimeError as exc:  # Python is shutting down
            debug(f"[AUDIO] Aborting the output: {exc}")

    def _begin_move(self) -> None:
        if self._moving is None:
            self._moving = (self._played_to(), self._now())
            warning("[AUDIO] The output device is lost. Moving to the default output.")

    def _go_silent(self) -> None:
        position = self._moving[0] + self._now() - self._moving[1] if self._moving else self._played_to()
        self._silent = True
        warning("[AUDIO] No sound output. The picture goes on without sound.")
        if self.on_silent is not None and not self._stop.is_set():
            self.on_silent(position)

    def _move(self) -> None:
        """Let go of a lost output, so that the next chunk opens the default one."""
        self._begin_move()
        self._close_stream(abort=True)
        devices.refresh(sd, self)

    def _open_again(self, samples_out: int) -> tuple["sd.OutputStream | None", int]:
        """Open a stream after one was closed. Returns it, or ``None``, and the samples skipped."""
        try:
            stream = self._open_stream()
        except Exception as e:
            debug(f"[AUDIO] The output cannot be opened: {e}")
            self._go_silent()
            return None, 0
        audio_input = self.audio_input
        skipped = 0
        if self._moving is not None and not getattr(audio_input, "is_live", False):
            # Skip what should have been heard meanwhile. A live input skips by itself.
            position, at = self._moving
            next_chunk = getattr(audio_input, "next_chunk", audio_input.read)
            played = getattr(audio_input, "played", None)
            while (samples_out + skipped) / audio_input.sample_rate < position + self._now() - at:
                chunk = next_chunk()
                if chunk.shape[0] == 0:
                    break
                if played is not None:
                    played(chunk)
                skipped += len(chunk)
        return stream, skipped

    def _stream(self) -> None:  # noqa: C901
        audio_input = self.audio_input
        samplerate = audio_input.sample_rate
        channels = audio_input.num_channels
        chunk_size = audio_input.chunk_size

        info(
            f"[AUDIO] Streaming audio from {audio_input.device_name} at {samplerate} Hz with {channels} channels, "
            f"chunk size: {chunk_size} samples ({chunk_size / samplerate * 1000:.1f}ms)"
        )

        stream = self._open_stream()
        # Timing monitoring for buffer underruns
        last_chunk_time = self._now()
        expected_interval = chunk_size / samplerate
        buffer_underruns = 0
        consecutive_underruns = 0
        chunks_processed = 0
        samples_out = round(self._start * samplerate)
        failures = 0
        moves = 0
        # The input's timeline moves only once a chunk has gone out.
        next_chunk = getattr(audio_input, "next_chunk", audio_input.read)
        played = getattr(audio_input, "played", None)

        while not self._stop.is_set():
            if self._pause.is_set():  # the list of devices is being made anew
                self._close_stream()
                while self._pause.is_set() and not self._stop.is_set():
                    time.sleep(0.01)
                continue
            try:
                if self._stream_open is None:
                    stream, skipped = self._open_again(samples_out)
                    if stream is None:
                        break
                    samples_out += skipped

                chunk = next_chunk()

                # Check if we got a zero chunk (no audio data)
                if chunk.shape[0] == 0:
                    break  # End of file

                # Ensure chunk is the right shape and type
                if chunk.shape[1] != channels:
                    # If we have more channels than expected, take the first ones
                    chunk = chunk[:, :channels]

                # Write to stream with error handling
                self._writing_since = self._now()
                try:
                    stream.write(chunk.astype("float32"))
                finally:
                    self._writing_since = None
                if played is not None:
                    played(chunk)
                samples_out += len(chunk)
                current_time = self._now()
                self._anchor = (samples_out / samplerate, len(chunk) / samplerate, current_time)
                self._moving = None
                chunks_processed += 1
                failures = moves = 0

                # Monitor timing for buffer underruns
                actual_interval = current_time - last_chunk_time

                # Log progress every 100 chunks
                if chunks_processed % 100 == 0:
                    current_latency = actual_interval * 1000  # Convert to milliseconds
                    debug(f"[AUDIO] Processed {chunks_processed} chunks, latency: {current_latency:.1f}ms")
                if actual_interval > expected_interval * 1.2:  # Allow some tolerance
                    buffer_underruns += 1
                    consecutive_underruns += 1
                    if consecutive_underruns >= 10:  # Log after 3 consecutive underruns
                        warning(
                            f"[AUDIO] Sustained buffer underruns detected (total: {buffer_underruns}). "
                            f"Last expected: {expected_interval * 1000:.1f}ms, "
                            f"actual: {actual_interval * 1000:.1f}ms"
                        )
                        consecutive_underruns = 0
                else:
                    consecutive_underruns = 0

                last_chunk_time = current_time

            except Exception as e:
                if self._stop.is_set():
                    break  # aborted by stop(): no other output is wanted
                if self._pause.is_set():
                    continue  # aborted so that the list can be made anew
                gone = isinstance(e, getattr(sd, "PortAudioError", ())) or self._moving is not None
                if gone and moves < _MAX_MOVES:
                    moves += 1
                    self._move()
                    continue
                error(f"[AUDIO ERROR] Failed to process chunk: {e}")
                failures += 1
                if gone or failures >= _MAX_FAILURES:
                    error("[AUDIO ERROR] Giving up on playback; the picture goes on without sound.")
                    self._go_silent()
                    break
                # Small delay to prevent tight error loops
                time.sleep(0.001)

        info(f"[AUDIO] Playback loop ended. Processed {chunks_processed} chunks total.")
