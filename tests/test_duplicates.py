import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, PngImagePlugin

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import duplicates
import test_rename_files as rename_tests


class DuplicateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def photo(self, name, size=(12, 8), color='red', **options):
        path = str(self.folder / name)
        with Image.new('RGB', size, color) as image:
            image.save(path, **options)
        return path

    def scan(self, paths, **options):
        return duplicates.find_duplicate_photos(paths, lambda message: None, **options)

    def test_metadata_and_filename_are_ignored(self):
        first = self.photo('a.png')
        metadata = PngImagePlugin.PngInfo()
        metadata.add_text('Comment', 'Shared by another person')
        second = self.photo('unrelated.png', pnginfo=metadata)
        self.assertNotEqual(Path(first).read_bytes(), Path(second).read_bytes())
        self.assertEqual(self.scan([second, first]), [(second, first)])

    def test_unique_dimensions_never_decode_pixels(self):
        paths = [self.photo('a.png'), self.photo('b.png', size=(13, 8))]
        with patch.object(duplicates, 'pixel_bytes', side_effect=AssertionError('Decoded unique size')):
            self.assertEqual(self.scan(paths), [])

    def test_single_pixel_difference_is_preserved(self):
        first = self.photo('a.png')
        second = self.photo('b.png')
        with Image.open(second) as image:
            image.putpixel((0, 0), (254, 0, 0))
            image.save(second)
        self.assertEqual(self.scan([first, second]), [])

    def test_orientation_applied_before_comparison(self):
        first = str(self.folder / 'a.png')
        second = str(self.folder / 'b.png')
        with Image.new('RGB', (12, 8), 'red') as image:
            image.putpixel((0, 0), (0, 0, 255))
            image.save(first)
            rotated = image.transpose(Image.Transpose.ROTATE_90)
            exif = Image.Exif()
            exif[274] = 6
            rotated.save(second, exif=exif)
            rotated.close()
        self.assertEqual(self.scan([first, second]), [(second, first)])

    def test_color_profiles_are_not_ignored(self):
        first = self.photo('a.png', icc_profile=b'profile A')
        second = self.photo('b.png', icc_profile=b'profile B')
        self.assertEqual(self.scan([first, second]), [])

    def test_fingerprint_match_still_requires_exact_pixels(self):
        first = self.photo('a.png')
        second = self.photo('b.png', color='blue')
        with patch.object(duplicates.hashlib, 'sha256') as fingerprint:
            fingerprint.return_value.digest.return_value = b'forced match'
            self.assertEqual(self.scan([first, second]), [])

    def test_videos_are_never_opened(self):
        video = self.folder / 'a.mov'
        video.write_bytes(b'video')
        with patch.object(duplicates.Image, 'open', side_effect=AssertionError('Opened video')):
            self.assertEqual(self.scan([str(video)]), [])

    def test_unreadable_photo_is_retained(self):
        broken = self.folder / 'broken.jpg'
        broken.write_bytes(b'not an image')
        self.assertEqual(self.scan([str(broken), self.photo('a.png')]), [])

    def test_transparency_difference_is_preserved(self):
        paths = []
        for name, alpha in [('a.png', 255), ('b.png', 254)]:
            path = str(self.folder / name)
            with Image.new('RGBA', (12, 8), (255, 0, 0, alpha)) as image:
                image.save(path)
            paths.append(path)
        self.assertEqual(self.scan(paths), [])

    def test_multiple_frames_are_retained(self):
        paths = []
        with Image.new('RGB', (12, 8), 'red') as first, Image.new('RGB', (12, 8), 'blue') as second:
            for name in ('a.gif', 'b.gif'):
                path = str(self.folder / name)
                first.save(path, save_all=True, append_images=[second])
                paths.append(path)
        self.assertEqual(self.scan(paths), [])


class DuplicateWorkflowTests(unittest.TestCase):
    setUp = rename_tests.RenameTests.setUp
    make_heic = rename_tests.RenameTests.make_heic
    run_rename = rename_tests.RenameTests.run_rename

    def test_all_options_preserve_live_pair_and_originals(self):
        first = self.make_heic('a.HEIC')
        paired = self.folder / 'z.HEIC'
        paired.write_bytes(first.read_bytes())
        (self.folder / 'z.MOV').write_bytes(b'live motion')
        (self.folder / 'real.MOV').write_bytes(b'live motion')
        self.run_rename(remove_duplicates=True, keep_live_photo_stills=True,
                        convert_heic=True, tag='Trip', include_minutes_seconds=True)
        self.assertTrue((self.folder / 'duplicates' / 'a.HEIC').exists())
        self.assertTrue((self.folder / 'original_heics' / 'z.HEIC').exists())
        self.assertTrue((self.folder / 'original_live_photo_movs' / 'z.MOV').exists())
        self.assertEqual(len(list(self.folder.glob('*.jpg'))), 1)
        self.assertEqual(len(list(self.folder.glob('*.MOV'))), 1)

    def test_disabled_option_keeps_duplicate_photos(self):
        first = self.make_heic('a.HEIC')
        (self.folder / 'b.HEIC').write_bytes(first.read_bytes())
        self.run_rename()
        self.assertEqual(len(list(self.folder.glob('*.HEIC'))), 2)
        self.assertFalse((self.folder / 'duplicates').exists())

    def test_archive_failure_keeps_duplicate_in_folder(self):
        first = self.make_heic('a.HEIC')
        (self.folder / 'b.HEIC').write_bytes(first.read_bytes())
        import rename_files as app
        with patch.object(app, 'archive_original', side_effect=PermissionError('Denied')):
            self.run_rename(remove_duplicates=True)
        self.assertEqual(len(list(self.folder.glob('*.HEIC'))), 2)

    def test_duplicate_archive_collision_preserves_both(self):
        first = self.make_heic('a.HEIC')
        original = first.read_bytes()
        (self.folder / 'b.HEIC').write_bytes(original)
        archive = self.folder / 'duplicates'
        archive.mkdir()
        (archive / 'b.HEIC').write_bytes(b'old copy')
        self.run_rename(remove_duplicates=True)
        self.assertEqual((archive / 'b.HEIC').read_bytes(), b'old copy')
        self.assertEqual((archive / 'b_2.HEIC').read_bytes(), original)
