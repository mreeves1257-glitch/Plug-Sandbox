import tempfile
import unittest
from pathlib import Path
from drive_path_translator import stage_resource

class FakeDrive:
    def children(self, folder):
        if folder == "root":
            return [{"id":"sub","name":"Programs","mimeType":"application/vnd.google-apps.folder"},
                    {"id":"wav","name":"note.wav","mimeType":"audio/wav"}]
        return [{"id":"sfz","name":"piano.sfz","mimeType":"text/plain"}]
    def download(self, item, path):
        path.write_text(item["id"])

class TestTranslator(unittest.TestCase):
    def test_tree(self):
        with tempfile.TemporaryDirectory() as d:
            p=stage_resource("PIANO","root",d,FakeDrive())
            self.assertEqual((p/"Programs"/"piano.sfz").read_text(),"sfz")
            self.assertEqual((p/"note.wav").read_text(),"wav")
            with self.assertRaises(FileExistsError):
                stage_resource("PIANO","root",d,FakeDrive())
    def test_traversal(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                stage_resource("../bad","root",d,FakeDrive())
    def test_bad_name_cleans_up(self):
        class Bad(FakeDrive):
            def children(self, folder):
                return [{"id":"x","name":"../bad","mimeType":"audio/wav"}]
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                stage_resource("PIANO","root",d,Bad())
            self.assertEqual(list(Path(d).iterdir()), [])

if __name__ == "__main__":
    unittest.main()
