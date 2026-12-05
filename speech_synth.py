"""
speech_synth.py - Stage 2 of the audiobook pipeline

Streaming text-to-speech with Piper (en_US-amy-low).
  * Audio is synthesized in chunks and played live. No MP3 or WAV is written.
  * play(), pause(), stop()
  * next_chunk(), prev_chunk(), seek(index)
  * set_rate(1.25) changes speed. The current chunk restarts at the new speed.
  * A background thread synthesizes the next chunks while the current one plays.

Install:
    pip install piper-tts sounddevice

Run the self-tests (no audio device needed):
    python speech_synth.py
Read a text file with keyboard controls:
    python speech_synth.py mybook.txt
"""

from array import array
import os
import re
import sys
import threading
import time
import urllib.request

try:
    import sounddevice as sd
except (ImportError, OSError):   # OSError when the PortAudio library is missing
    sd = None
try:
    from piper import PiperVoice, SynthesisConfig
except ImportError:
    PiperVoice = None
    SynthesisConfig = None


# ---------------------------------------------------------------------------
# Errors and settings
# ---------------------------------------------------------------------------

class SpeechError(Exception):
    """Base class for every error raised by this module."""


class DependencyError(SpeechError):
    """A required Python package is missing."""


class ModelError(SpeechError):
    """The voice model cannot be downloaded or loaded."""


MODEL_NAME = "kokoro-int8"       # story-quality engine, runs on CPU
KOKORO_VOICE = "af_heart"        # warm female narrator
DEFAULT_MODEL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
MIN_RATE, MAX_RATE = 0.5, 2.5
BLOCK_MS = 50          # playback granularity: pause and seek react within about this time


# ---------------------------------------------------------------------------
# Model download
# ---------------------------------------------------------------------------

def ensure_model(model_name=MODEL_NAME, model_dir=DEFAULT_MODEL_DIR):
    """Downloads the .onnx model and its config if missing. Returns (onnx_path, config_path)."""
    try:
        lang_region, name, quality = model_name.split("-")
    except ValueError as e:
        raise ModelError(f"Model name must look like en_US-amy-low, got {model_name!r}.") from e
    lang = lang_region.split("_")[0]
    base = (f"https://huggingface.co/rhasspy/piper-voices/resolve/main/"
            f"{lang}/{lang_region}/{name}/{quality}/")
    try:
        os.makedirs(model_dir, exist_ok=True)
    except OSError as e:
        raise ModelError(f"Cannot create model folder {model_dir}: {e}") from e

    onnx_path = os.path.join(model_dir, model_name + ".onnx")
    config_path = onnx_path + ".json"
    for filename, dest in [(model_name + ".onnx", onnx_path),
                           (model_name + ".onnx.json", config_path)]:
        if os.path.exists(dest):
            continue
        print(f"Downloading {filename} (first run only)...")
        tmp = dest + ".part"
        try:
            urllib.request.urlretrieve(base + filename, tmp)
            os.replace(tmp, dest)
        except Exception as e:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise ModelError(f"Cannot download {filename}. Check your internet connection. ({e})") from e
    return onnx_path, config_path


def _load_voice(model_name, model_dir):
    if model_name.startswith("kokoro"):
        return _load_kokoro(model_dir, KOKORO_VOICE)
    if PiperVoice is None:
        raise DependencyError("piper-tts is not installed. Run: pip install piper-tts")
    onnx_path, config_path = ensure_model(model_name, model_dir)
    try:
        return PiperVoice.load(onnx_path, config_path=config_path)
    except Exception as e:
        raise ModelError(f"Cannot load voice model {model_name}: {e}") from e

# ---------------------------------------------------------------------------
# Kokoro engine (natural story voices). Wrapped so StreamingReader can use it
# exactly like a Piper voice.
# ---------------------------------------------------------------------------

KOKORO_BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
KOKORO_FILES = ["kokoro-v1.0.int8.onnx", "voices-v1.0.bin"]


class _KokoroConfig:
    sample_rate = 24000          # Kokoro always outputs 24 kHz


class _PcmChunk:
    def __init__(self, pcm):
        self.audio_int16_bytes = pcm


class KokoroVoice:
    """Adapter: exposes synthesize() and config.sample_rate, the same interface as Piper."""

    def __init__(self, kokoro, voice_name, lang="en-us"):
        self._kokoro = kokoro
        self._voice = voice_name
        self._lang = lang
        self.config = _KokoroConfig()

    def synthesize(self, text, syn_config=None):
        import numpy as np
        length_scale = getattr(syn_config, "length_scale", 1.0) or 1.0
        speed = min(max(1.0 / length_scale, 0.5), 2.0)     # Kokoro's safe speed range
        samples, _ = self._kokoro.create(text, voice=self._voice, speed=speed, lang=self._lang)
        pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
        yield _PcmChunk(pcm)


def _load_kokoro(model_dir, voice_name):
    try:
        from kokoro_onnx import Kokoro
    except ImportError as e:
        raise DependencyError("kokoro-onnx is not installed. Run: pip install kokoro-onnx") from e

    try:
        os.makedirs(model_dir, exist_ok=True)
    except OSError as e:
        raise ModelError(f"Cannot create model folder {model_dir}: {e}") from e

    paths = []
    for filename in KOKORO_FILES:
        dest = os.path.join(model_dir, filename)
        if not os.path.exists(dest):
            print(f"Downloading {filename} (first run only)...")
            tmp = dest + ".part"
            try:
                urllib.request.urlretrieve(KOKORO_BASE + filename, tmp)
                os.replace(tmp, dest)
            except Exception as e:
                if os.path.exists(tmp):
                    os.remove(tmp)
                raise ModelError(f"Cannot download {filename}. Check your internet connection. ({e})") from e
        paths.append(dest)

    try:
        return KokoroVoice(Kokoro(paths[0], paths[1]), voice_name)
    except Exception as e:
        print(f"Cannot load Kokoro model: {e}")
# ---------------------------------------------------------------------------
# Chunking
# ---------------------------------------------------------------------------

def split_chunks(text, max_chars=250):
    """
    Splits text into sentence groups of up to max_chars characters.
    Newlines count as sentence breaks. A single sentence longer than max_chars stays whole.
    """
    if not isinstance(max_chars, int) or max_chars < 20:
        raise SpeechError("max_chunk_chars must be an integer of at least 20.")
    sentences = re.split(r"(?<=[.!?;:])\s+|\n+", text.strip())
    chunks, current = [], ""
    for s in sentences:
        s = s.strip()
        if not s:
            continue
        if current and len(current) + 1 + len(s) > max_chars:
            chunks.append(current)
            current = s
        else:
            current = (current + " " + s).strip()
    if current:
        chunks.append(current)
    return chunks

def _shape_edges(pcm, sample_rate, fade_ms=8, gap_ms=120):
    """Fades the start and end of a chunk to remove clicks, then adds a short pause."""
    samples = array("h")
    samples.frombytes(pcm)
    n = min(len(samples) // 2, sample_rate * fade_ms // 1000)
    last = len(samples) - 1
    for i in range(n):
        g = i / n
        samples[i] = int(samples[i] * g)
        samples[last - i] = int(samples[last - i] * g)
    samples.extend([0] * (sample_rate * gap_ms // 1000))
    return samples.tobytes()
# ---------------------------------------------------------------------------
# Streaming reader
# ---------------------------------------------------------------------------

class StreamingReader:
    """
    Parameters:
        source          Text, or a list of paragraphs (for example the blocks from pdf_extractor).
        model_name      Piper voice. Default "en_US-amy-low".
        model_dir       Folder for the model. Default ./models next to this file.
        speed           Playback speed. 1.0 is normal, 1.25 is faster, 0.8 is slower.
        max_chunk_chars Maximum characters per chunk. Smaller chunks start faster.
        lookahead       How many chunks ahead of the playhead to synthesize.
        voice           A ready voice object. Skips the model download (used for tests).
        output_factory  Function(sample_rate) returning an audio stream. Default: sounddevice.
    """

    def __init__(self, source, model_name=MODEL_NAME, model_dir=None, speed=1.0,
                     max_chunk_chars=400, lookahead=3, voice=None, output_factory=None,
                     noise_scale=0.667, noise_w_scale=0.8, volume=1.0):
        text = "\n".join(source) if isinstance(source, (list, tuple)) else source
        if not isinstance(text, str):
            raise SpeechError("source must be a string or a list of strings.")
        self.chunks = split_chunks(text, max_chunk_chars)
        if not self.chunks:
            raise SpeechError("There is no readable text to speak.")
        if not isinstance(lookahead, int) or isinstance(lookahead, bool) or lookahead < 1:
            raise SpeechError("lookahead must be an integer of at least 1.")
        self.lookahead = lookahead
        self.noise_scale = noise_scale      # voice variation: higher sounds more expressive
        self.noise_w_scale = noise_w_scale  # timing variation: higher sounds less rigid
        self.volume = volume              # output volume: 0.0 to 2.0
        self._check_rate(speed)
        self._rate = float(speed)
        self._length_scale = 1.0 / self._rate

        self.voice = voice or _load_voice(model_name, model_dir or DEFAULT_MODEL_DIR)
        self.sample_rate = self.voice.config.sample_rate
        self._block_bytes = max(2, int(self.sample_rate * BLOCK_MS / 1000) * 2)

        if output_factory is None:
            if sd is None:
                raise DependencyError("sounddevice is not installed. Run: pip install sounddevice")
            output_factory = lambda sr: sd.RawOutputStream(samplerate=sr, channels=1, dtype="int16")
        self._output_factory = output_factory

        # Shared state. Every change happens under self._cond.
        self._cond = threading.Condition()
        self._cache = {}          # chunk index -> 16-bit PCM bytes
        self._index = 0           # current chunk
        self._offset = 0          # byte position inside the current chunk
        self._pos_gen = 0         # bumped on any position jump, so stale writes are ignored
        self._cfg_gen = 0         # bumped on rate change, so stale synthesis is discarded
        self._playing = False
        self._paused = False
        self._closed = False
        self._error = None

        self._synth_thread = threading.Thread(target=self._synth_loop, daemon=True)
        self._play_thread = threading.Thread(target=self._play_loop, daemon=True)
        self._synth_thread.start()
        self._play_thread.start()

    # ----- public controls -----

    def play(self):
        """Start playback, or resume after pause. Restarts from the beginning after the last chunk."""
        with self._cond:
            self._check_open()
            if self._playing and self._paused:
                self._paused = False
            elif not self._playing:
                if self._index >= len(self.chunks):
                    self._index, self._offset = 0, 0
                    self._pos_gen += 1
                    self._trim_cache()
                self._error = None
                self._playing = True
                self._paused = False
            self._cond.notify_all()

    def pause(self):
        with self._cond:
            if self._playing:
                self._paused = True
                self._cond.notify_all()

    def stop(self):
        """Stop playback. The position stays on the current chunk, from its beginning."""
        with self._cond:
            self._playing = False
            self._paused = False
            self._offset = 0
            self._pos_gen += 1
            self._cond.notify_all()

    def seek(self, index):
        """Jump to a chunk by its index (0 to total - 1)."""
        total = len(self.chunks)
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < total:
            raise SpeechError(f"Chunk index must be between 0 and {total - 1}, got {index}.")
        with self._cond:
            self._index = index
            self._offset = 0
            self._pos_gen += 1
            self._trim_cache()
            self._cond.notify_all()

    def next_chunk(self):
        self.seek(min(self._index + 1, len(self.chunks) - 1))

    def prev_chunk(self):
        self.seek(max(self._index - 1, 0))

    def set_rate(self, rate):
        """
        Change speed. Chunks already synthesized are discarded and rebuilt at the new speed.
        The current chunk restarts from its beginning.
        """
        self._check_rate(rate)
        with self._cond:
            self._rate = float(rate)
            self._length_scale = 1.0 / self._rate
            self._cfg_gen += 1
            self._cache.clear()
            self._offset = 0
            self._pos_gen += 1
            self._cond.notify_all()

    def set_volume(self, volume):
        """Change volume. Chunks already synthesized are rebuilt at the new volume."""
        with self._cond:
            self.volume = volume
            self._cfg_gen += 1
            self._cache.clear()
            self._offset = 0
            self._pos_gen += 1
            self._cond.notify_all()

    def status(self):
        with self._cond:
            total = len(self.chunks)
            return {
                "chunk": min(self._index, total - 1),
                "total": total,
                "text": self.chunks[min(self._index, total - 1)],
                "playing": self._playing,
                "paused": self._paused,
                "rate": self._rate,
                "error": self._error,
            }

    def close(self):
        """Stop everything and release the audio device. Call when done."""
        with self._cond:
            self._closed = True
            self._playing = False
            self._cond.notify_all()
        self._play_thread.join(timeout=2)
        self._synth_thread.join(timeout=2)

    # ----- helpers -----

    @staticmethod
    def _check_rate(rate):
        if isinstance(rate, bool) or not isinstance(rate, (int, float)):
            raise SpeechError(f"Speed must be a number, got {rate!r}.")
        if not MIN_RATE <= rate <= MAX_RATE:
            raise SpeechError(f"Speed must be between {MIN_RATE} and {MAX_RATE}, got {rate}.")

    def _check_open(self):
        if self._closed:
            raise SpeechError("This reader is closed.")

    def _trim_cache(self):
        """Keeps one chunk behind and the lookahead window ahead. Drops the rest to save memory."""
        lo, hi = self._index - 1, self._index + self.lookahead
        for key in list(self._cache):
            if key < lo or key > hi:
                del self._cache[key]

    def _next_missing(self):
        end = min(self._index + self.lookahead + 1, len(self.chunks))
        for i in range(self._index, end):
            if i not in self._cache:
                return i
        return None

    def _synthesize(self, text, length_scale):
            cfg = None
            if SynthesisConfig:
                cfg = SynthesisConfig(length_scale=length_scale,
                                      noise_scale=self.noise_scale,
                                      noise_w_scale=self.noise_w_scale,
                                      volume=self.volume)
            raw = b"".join(c.audio_int16_bytes for c in self.voice.synthesize(text, syn_config=cfg))
            return _shape_edges(raw, self.sample_rate)

    # ----- background threads -----

    def _synth_loop(self):
        """Fills the cache with the chunks just ahead of the playhead."""
        while True:
            with self._cond:
                while not self._closed:
                    target = self._next_missing()
                    if target is not None and self._error is None:
                        break
                    self._cond.wait()
                if self._closed:
                    return
                gen, scale = self._cfg_gen, self._length_scale
            try:
                pcm = self._synthesize(self.chunks[target], scale)
            except Exception as e:
                with self._cond:
                    self._error = f"Synthesis failed on chunk {target}: {e}"
                    self._playing = False
                    self._cond.notify_all()
                continue
            with self._cond:
                in_window = self._index - 1 <= target <= self._index + self.lookahead
                if gen == self._cfg_gen and in_window and target not in self._cache:
                    self._cache[target] = pcm
                self._cond.notify_all()

    def _play_loop(self):
        """Writes small blocks to the audio device. Pausing and seeking take effect within one block."""
        stream = None
        active = False
        try:
            while True:
                with self._cond:
                    if self._closed:
                        break
                    if self._playing and self._index >= len(self.chunks):
                        self._playing = False          # reached the end
                        self._cond.notify_all()
                    ready = (self._playing and not self._paused
                             and self._index < len(self.chunks)
                             and self._index in self._cache)
                    if not ready:
                        self._cond.wait(0.05)
                        pcm = None
                    else:
                        pcm = self._cache[self._index]
                        if not pcm:                    # chunk with no audio: skip it
                            self._index += 1
                            self._offset = 0
                            self._trim_cache()
                            self._cond.notify_all()
                            continue
                        piece = pcm[self._offset:self._offset + self._block_bytes]
                        pos_gen = self._pos_gen

                if pcm is None:
                    if active:
                        stream.stop()
                        active = False
                    continue

                if stream is None:
                    stream = self._output_factory(self.sample_rate)
                if not active:
                    stream.start()
                    active = True
                stream.write(piece)                    # blocks while the sound card plays

                with self._cond:
                    if pos_gen == self._pos_gen:       # position was not changed by a seek
                        self._offset += len(piece)
                        if self._offset >= len(pcm):
                            self._index += 1
                            self._offset = 0
                            self._trim_cache()
                        self._cond.notify_all()
        except Exception as e:
            with self._cond:
                self._error = f"Playback failed: {e}"
                self._playing = False
                self._cond.notify_all()
        finally:
            if stream is not None:
                try:
                    if active:
                        stream.stop()
                    stream.close()
                except Exception:
                    pass


# ---------------------------------------------------------------------------
# Self-tests. Run with: python speech_synth.py
# No audio device or model download is needed: a fake voice and fake output are used.
# ---------------------------------------------------------------------------

class _FakeChunk:
    def __init__(self, data):
        self.audio_int16_bytes = data


class _FakeConfig:
    sample_rate = 1000


class _FakeVoice:
    """Each sentence produces 100 samples (0.1 s at 1000 Hz)."""
    def __init__(self, fail_on=None):
        self.config = _FakeConfig()
        self.fail_on = fail_on

    def synthesize(self, text, syn_config=None):
        if self.fail_on and self.fail_on in text:
            raise RuntimeError("fake synthesis failure")
        yield _FakeChunk(b"\x01\x00" * 100)


class _FakeStream:
    """Simulates real-time output by sleeping for the duration of each write."""
    def __init__(self, sample_rate):
        self.sr = sample_rate
        self.written = 0
        self.active = False

    def start(self):
        self.active = True

    def stop(self):
        self.active = False

    def close(self):
        pass

    def write(self, data):
        time.sleep(len(data) / 2 / self.sr)
        self.written += len(data)


TEXT = " ".join(f"Sentence {i}." for i in range(1, 11))   # 10 chunks with max_chunk_chars=20


def _make(text=TEXT, voice=None, **kwargs):
    streams = []

    def factory(sr):
        s = _FakeStream(sr)
        streams.append(s)
        return s

    reader = StreamingReader(text, voice=voice or _FakeVoice(), output_factory=factory,
                             max_chunk_chars=20, **kwargs)
    return reader, streams


def _wait_for(condition, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False


def _expect(exc_type, func, *args, **kwargs):
    try:
        func(*args, **kwargs)
    except exc_type:
        return
    except Exception as e:
        raise AssertionError(f"expected {exc_type.__name__}, got {type(e).__name__}: {e}")
    raise AssertionError(f"expected {exc_type.__name__}, but nothing was raised")


def test_split_chunks():
    assert split_chunks("One sentence here. Two sentence here. Three!", 20) == \
        ["One sentence here.", "Two sentence here.", "Three!"]
    assert split_chunks("A line\nAnother line.", 100) == ["A line Another line."]
    assert split_chunks("   ", 100) == []
    _expect(SpeechError, split_chunks, "text", 5)


def test_empty_text_rejected():
    _expect(SpeechError, StreamingReader, "   ", voice=_FakeVoice())


def test_bad_arguments():
    reader, _ = _make()
    try:
        _expect(SpeechError, reader.set_rate, 10)
        _expect(SpeechError, reader.set_rate, "fast")
        _expect(SpeechError, reader.seek, 99)
        _expect(SpeechError, reader.seek, -1)
    finally:
        reader.close()


def test_playback_completes():
    reader, streams = _make()
    try:
        reader.play()
        assert _wait_for(lambda: not reader.status()["playing"]), "playback did not finish"
        assert reader.status()["chunk"] == len(reader.chunks) - 1
        expected = sum(len(reader._synthesize(c, 1.0)) for c in reader.chunks)
        written = sum(s.written for s in streams)
        assert written == expected, f"wrote {written} bytes, expected {expected}"
    finally:
        reader.close()


def test_pause_halts_progress():
    reader, _ = _make()
    try:
        reader.play()
        assert _wait_for(lambda: reader.status()["chunk"] >= 2), "playback never reached chunk 2"
        reader.pause()
        time.sleep(0.1)
        before = reader.status()["chunk"], reader._offset
        time.sleep(0.3)
        after = reader.status()["chunk"], reader._offset
        assert before == after, f"position moved while paused: {before} -> {after}"
        assert reader.status()["paused"], "status should report paused"
        reader.play()                                   # resume
        assert _wait_for(lambda: not reader.status()["playing"]), "did not finish after resume"
    finally:
        reader.close()


def test_seek_and_navigation():
    reader, _ = _make()
    try:
        reader.seek(3)
        assert reader.status()["chunk"] == 3
        reader.next_chunk()
        assert reader.status()["chunk"] == 4
        reader.prev_chunk()
        reader.prev_chunk()
        assert reader.status()["chunk"] == 2
        for _ in range(10):
            reader.prev_chunk()
        assert reader.status()["chunk"] == 0, "prev should stop at the first chunk"
        reader.seek(len(reader.chunks) - 1)
        reader.next_chunk()
        assert reader.status()["chunk"] == len(reader.chunks) - 1, "next should stop at the last chunk"
    finally:
        reader.close()


def test_rate_change():
    reader, _ = _make()
    try:
        reader.seek(4)
        reader.set_rate(2.0)
        assert abs(reader._length_scale - 0.5) < 1e-9, reader._length_scale
        assert reader.status()["rate"] == 2.0
        assert reader.status()["chunk"] == 4, "rate change should keep the current chunk"
    finally:
        reader.close()


def test_synthesis_error_reported():
    reader, _ = _make("Good one. Bad chunk here.", voice=_FakeVoice(fail_on="Bad"),
                      lookahead=1)
    try:
        reader.play()
        assert _wait_for(lambda: reader.status()["error"] is not None), "error was not reported"
        assert "Synthesis failed" in reader.status()["error"]
    finally:
        reader.close()


def run_self_tests():
    if PiperVoice is None or sd is None:
        print("Note: piper-tts or sounddevice is not installed. The tests use fakes, so they still run.")
    tests = [
        test_split_chunks, test_empty_text_rejected, test_bad_arguments,
        test_playback_completes, test_pause_halts_progress, test_seek_and_navigation,
        test_rate_change, test_synthesis_error_reported,
    ]
    passed = failed = 0
    for test in tests:
        try:
            test()
            passed += 1
            print(f"  PASS  {test.__name__}")
        except Exception as e:
            failed += 1
            print(f"  FAIL  {test.__name__}: {e}")
    print(f"\n{passed} passed, {failed} failed")
    return 0 if failed == 0 else 1


# ---------------------------------------------------------------------------
# Keyboard controls for a text file
# ---------------------------------------------------------------------------

HELP = ("Commands: p = play/pause | n = next | b = back | s = stop | "
        "r <speed> = rate (e.g. r 1.25) | g <number> = go to chunk | q = quit")


def _interactive(path):
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            text = f.read()
    except OSError as e:
        print(f"Cannot read file: {e}")
        return 1
    try:
        reader = StreamingReader(text)
    except SpeechError as e:
        print(f"Error: {e}")
        return 1

    print(f"{len(reader.chunks)} chunks loaded.")
    print(HELP)
    reader.play()
    try:
        while True:
            st = reader.status()
            if st["error"]:
                print(f"Error: {st['error']}")
                break
            try:
                cmd = input(f"[{st['chunk'] + 1}/{st['total']}] > ").split()
            except (EOFError, KeyboardInterrupt):
                break
            if not cmd:
                continue
            key = cmd[0].lower()
            try:
                if key == "q":
                    break
                elif key == "p":
                    if st["playing"] and not st["paused"]:
                        reader.pause()
                    else:
                        reader.play()
                elif key == "n":
                    reader.next_chunk()
                elif key == "b":
                    reader.prev_chunk()
                elif key == "s":
                    reader.stop()
                elif key == "r":
                    reader.set_rate(float(cmd[1]))
                elif key == "g":
                    reader.seek(int(cmd[1]) - 1)
                else:
                    print(HELP)
            except (SpeechError, IndexError, ValueError) as e:
                print(f"Error: {e}")
    finally:
        reader.close()
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(_interactive(sys.argv[1]))
    sys.exit(run_self_tests())
