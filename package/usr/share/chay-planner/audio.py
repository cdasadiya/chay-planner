"""Optional offline capture, speech recognition and playback via FFmpeg."""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from widgets import GLib, Gtk, label, popup


MODEL = Path("/usr/share/pocketsphinx/model/en-us")


def check_voice(model):
    if not shutil.which("ffmpeg"):
        raise ValueError("FFmpeg is missing. Run sudo apt install ffmpeg")
    if model is not None and not all((model / name).is_file() for name in
                                     ("en-us.lm.bin", "cmudict-en-us.dict", "en-us/mdef")):
        raise ValueError("English speech files are missing. Run sudo apt install --reinstall pocketsphinx-en-us")


def recognize(path, model=MODEL):
    check_voice(model)
    filters = (f"apad=pad_dur=2,asr=hmm={model}/en-us:dict={model}/cmudict-en-us.dict:"
               f"lm={model}/en-us.lm.bin,ametadata=mode=print:key=lavfi.asr.text:file=-")
    try:
        result = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path),
                                 "-af", filters, "-f", "null", "-"], timeout=60,
                                capture_output=True, text=True)
    except subprocess.TimeoutExpired as error:
        raise ValueError("Speech recognition timed out") from error
    if result.returncode:
        raise ValueError(result.stderr[:350] or "FFmpeg needs PocketSphinx ASR support")
    words = " ".join(re.findall(r"lavfi.asr.text=(.*)", result.stdout))
    if not words.strip():
        raise ValueError("No speech recognized. Check your microphone and try again.")
    return words.strip().capitalize()


def record(parent, dictate=False):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "voice.wav"
        check_voice(MODEL if dictate else None)
        try:
            process = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-f", "pulse", "-i",
                                        "default", "-ac", "1", "-ar", "16000", "-t", "120",
                                        str(path)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        except FileNotFoundError as error:
            raise ValueError("Install ffmpeg to record audio.") from error
        dialog = popup(parent, "Voice input" if dictate else "Voice note", "Stop & use")
        dialog.get_content_area().add(label("Recording from the default microphone · 2 min limit"))

        def check():
            if process.poll() is not None and dialog.get_visible():
                dialog.response(Gtk.ResponseType.OK)
            return True

        timer = GLib.timeout_add(300, check)
        dialog.show_all()
        use = dialog.run() == Gtk.ResponseType.OK
        GLib.source_remove(timer)
        dialog.destroy()
        try:
            _, errors = process.communicate(b"q", timeout=4)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise ValueError("Microphone did not respond")
        if not use:
            return None
        if process.returncode or not path.exists():
            raise ValueError(errors.decode(errors="replace")[:300] or "Recording failed")
        return recognize(path) if dictate else path.read_bytes()


def play(data):
    # Decode only WAV audio from the pipe. Never execute an attached file.
    proc = subprocess.Popen(["ffplay", "-autoexit", "-nodisp", "-loglevel", "error",
                             "-protocol_whitelist", "pipe", "-f", "wav", "-i", "pipe:0"],
                            stdin=subprocess.PIPE)
    import threading
    threading.Thread(target=proc.communicate, args=(data,), daemon=True).start()
