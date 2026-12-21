from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from audio import check_voice


class VoiceSetupTests(TestCase):
    @patch("audio.shutil.which", return_value=None)
    def test_missing_recorder(self, which):
        with self.assertRaisesRegex(ValueError, "apt install ffmpeg"):
            check_voice(None)

    @patch("audio.shutil.which", return_value="/usr/bin/ffmpeg")
    def test_partial_model_and_voice_note(self, which):
        with TemporaryDirectory() as folder:
            model = Path(folder)
            (model / "en-us.lm.bin").touch()
            check_voice(None)
            with self.assertRaisesRegex(ValueError, "pocketsphinx-en-us"):
                check_voice(model)

    @patch("audio.check_voice")
    @patch("audio.subprocess.run")
    def test_dictation_without_ffmpeg_asr(self, run, check):
        from audio import recognize
        run.return_value.returncode = 0
        for legacy, output in (("/usr/bin/pocketsphinx_continuous", "buy milk\ntomorrow"),
                               (None, '{"text":"buy milk tomorrow"}')):
            with patch("audio.shutil.which", return_value=legacy):
                run.return_value.stdout = output
                self.assertEqual(recognize("voice.wav"), "Buy milk tomorrow")
                command = run.call_args.args[0]
                self.assertEqual(command[0], legacy or "pocketsphinx")
                self.assertIn("voice.wav", command)

    @patch("audio.check_voice")
    @patch("audio.shutil.which", return_value="pocketsphinx_continuous")
    @patch("audio.subprocess.run")
    def test_silence(self, run, which, check):
        from audio import recognize
        run.return_value.returncode = 0
        run.return_value.stdout = ""
        with self.assertRaisesRegex(ValueError, "No speech"):
            recognize("voice.wav")
