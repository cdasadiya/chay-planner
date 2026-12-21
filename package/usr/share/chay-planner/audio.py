"""Capture and play audio with FFmpeg. Decode speech offline with PocketSphinx."""
import json
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

from widgets import GLib, Gtk, label, popup


MODEL = Path("/usr/share/pocketsphinx/model/en-us")


def check_voice(model):
    if not shutil.which("ffmpeg"):
        raise ValueError("FFmpeg is missing. Run sudo apt install ffmpeg")
    if model is not None and not all((model / name).is_file() for name in
                                     ("en-us.lm.bin", "cmudict-en-us.dict", "en-us/mdef")):
        raise ValueError("English speech files are missing. Run sudo apt install --reinstall pocketsphinx-en-us")
    if model is not None and not (shutil.which("pocketsphinx_continuous") or shutil.which("pocketsphinx")):
        raise ValueError("Offline dictation needs PocketSphinx. Run sudo apt install pocketsphinx")


def recognize(path, model=MODEL):
    """Decode the recorder's mono 16 kHz WAV without requiring FFmpeg's asr filter."""
    check_voice(model)
    legacy = shutil.which("pocketsphinx_continuous")
    options = ["-hmm", str(model / "en-us"), "-dict", str(model / "cmudict-en-us.dict"),
               "-lm", str(model / "en-us.lm.bin")]
    if legacy:
        command = [legacy, *options, "-infile", str(path), "-logfn", "/dev/null"]
    else:
        command = ["pocketsphinx", *options, "single", str(path)]
    try:
        result = subprocess.run(command, timeout=60, capture_output=True, text=True)
    except subprocess.TimeoutExpired as error:
        raise ValueError("Speech recognition timed out") from error
    if result.returncode:
        raise ValueError("Could not decode the recording. Check the microphone and English speech model.")
    return transcript(result.stdout, legacy=bool(legacy))


def transcript(output, *, legacy):
    """Read plain legacy hypotheses or the top-level PocketSphinx 5 transcript."""
    parts = []
    for line in output.splitlines():
        if not line.strip():
            continue
        text = line.strip()
        if not legacy:
            try:
                item = json.loads(line)
            except ValueError as error:
                raise ValueError("PocketSphinx returned invalid JSON. Check the installed version.") from error
            if not isinstance(item, dict) or not {"t", "text"}.intersection(item):
                raise ValueError("Missing transcript in PocketSphinx output. Check the installed version.")
            text = item.get("t", item.get("text"))
            if text is None:
                continue
            if not isinstance(text, str):
                raise ValueError("PocketSphinx returned a non-text transcript.")
        if text.strip() not in ("", "(null)", "<sil>", "[SPEECH]"):
            parts.append(text)
    if not parts:
        raise ValueError("No speech recognized. Check your microphone and try again.")
    words = " ".join(" ".join(parts).split())
    return words[0].upper() + words[1:]


def check_recording(path):
    # A decoder can invent words even on digital silence. Check the PCM samples.
    try:
        with wave.open(str(path), "rb") as recording:
            while samples := recording.readframes(16000):
                if samples.strip(b"\x00"):
                    return
    except (wave.Error, EOFError) as error:
        raise ValueError("Incomplete recording. Allow the microphone to start and try again.") from error
    raise ValueError("No speech recorded. Check the input device and microphone volume.")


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
        if dictate:
            check_recording(path)
            return recognize(path, MODEL)
        return path.read_bytes()


def play(data):
    # Decode only WAV audio from the pipe. Never execute an attached file.
    proc = subprocess.Popen(["ffplay", "-autoexit", "-nodisp", "-loglevel", "error",
                             "-protocol_whitelist", "pipe", "-f", "wav", "-i", "pipe:0"],
                            stdin=subprocess.PIPE)
    import threading
    threading.Thread(target=proc.communicate, args=(data,), daemon=True).start()
