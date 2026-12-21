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
