import unittest
import tempfile
from pathlib import Path
from PIL import Image
from app.utils.file_utils import validate_image_file

class TestImageValidation(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.dir_path = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_valid_image(self):
        # Create a valid test image
        img_path = self.dir_path / "test_valid.png"
        img = Image.new("RGB", (100, 100), color="red")
        img.save(img_path)

        # Should not raise any exception
        try:
            validate_image_file(img_path)
        except Exception as e:
            self.fail(f"validate_image_file raised unexpectedly: {e}")

    def test_missing_image_file(self):
        missing_path = self.dir_path / "non_existent.jpg"
        with self.assertRaises(ValueError) as ctx:
            validate_image_file(missing_path)
        self.assertIn("does not exist", str(ctx.exception))

    def test_empty_image_file(self):
        empty_path = self.dir_path / "empty.jpg"
        empty_path.write_bytes(b"")
        with self.assertRaises(ValueError) as ctx:
            validate_image_file(empty_path)
        self.assertIn("file is empty (0 bytes)", str(ctx.exception))

    def test_corrupted_image_file(self):
        corrupt_path = self.dir_path / "corrupt.jpeg"
        corrupt_path.write_bytes(b"This is plain text, not a valid JPEG image file.")
        with self.assertRaises(ValueError) as ctx:
            validate_image_file(corrupt_path)
        self.assertIn("Cannot identify image file format", str(ctx.exception))

if __name__ == "__main__":
    unittest.main()
