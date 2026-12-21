import datetime
import os
from pathlib import Path
import tempfile
import sys
import unittest
from unittest.mock import patch

from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import rename_files as app


class RenameTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def make_heic(self, name='photo.HEIC'):
        path = self.folder / name
        exif = Image.Exif()
        exif[306] = '2024:06:20 17:00:00'
        with Image.new('RGB', (12, 8), 'red') as image:
            image.save(path, format='HEIF', exif=exif)
        return path

    def test_conversion_writes_jpeg_and_preserves_metadata(self):
        source = self.make_heic()
        os.utime(source, (1700000000, 1700000000))
        original_bytes = source.read_bytes()
        destination = self.folder / 'converted.jpg'
        app.convert_heic_to_jpeg(source, destination)
        self.assertFalse(source.exists())
        archived = self.folder / 'original_heics' / source.name
        self.assertEqual(archived.read_bytes(), original_bytes)
        self.assertEqual(archived.stat().st_mtime, 1700000000)
        with Image.open(destination) as image:
            self.assertEqual(image.format, 'JPEG')
            self.assertEqual(image.size, (12, 8))
            self.assertEqual(image.getexif()[306], '2024:06:20 17:00:00')
        self.assertEqual(destination.stat().st_mtime, 1700000000)

    def test_conversion_never_overwrites(self):
        source = self.make_heic()
        destination = self.folder / 'existing.jpg'
        destination.write_bytes(b'existing')
        with self.assertRaises(FileExistsError):
            app.convert_heic_to_jpeg(source, destination)
        self.assertTrue(source.exists())
        self.assertEqual(destination.read_bytes(), b'existing')

    def test_failed_save_keeps_original_and_removes_partial_output(self):
        source = self.make_heic()
        destination = self.folder / 'failed.jpg'
        with patch.object(Image.Image, 'save', side_effect=OSError('Disk full')):
            with self.assertRaises(OSError):
                app.convert_heic_to_jpeg(source, destination)
        self.assertTrue(source.exists())
        self.assertFalse(destination.exists())

    def test_discovery_excludes_text_and_subfolders(self):
        for name in ('photo.HEIC', 'photo.jpg', 'video.MOV', 'notes.TXT'):
            (self.folder / name).touch()
        (self.folder / 'nested').mkdir()
        self.assertEqual(len(app.find_files(self.folder)), 3)

    def test_archive_collision_preserves_both_originals(self):
        source = self.make_heic()
        original_bytes = source.read_bytes()
        originals = self.folder / 'original_heics'
        originals.mkdir()
        (originals / source.name).write_bytes(b'older original')
        app.convert_heic_to_jpeg(source, self.folder / 'converted.jpg')
        self.assertEqual((originals / source.name).read_bytes(), b'older original')
        self.assertEqual((originals / 'photo_2.HEIC').read_bytes(), original_bytes)

    def test_failed_archive_keeps_original_and_removes_jpeg(self):
        source = self.make_heic()
        original_bytes = source.read_bytes()
        destination = self.folder / 'converted.jpg'
        with patch.object(app.os, 'rename', side_effect=PermissionError('Move denied')):
            with self.assertRaises(PermissionError):
                app.convert_heic_to_jpeg(source, destination)
        self.assertEqual(source.read_bytes(), original_bytes)
        self.assertFalse(destination.exists())

    def test_tag_validation(self):
        self.assertEqual(app.validate_tag(' Vacation '), 'Vacation')
        for tag in (' ', '../outside', 'bad\\tag', 'bad:tag', 'bad\nname'):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                app.validate_tag(tag)

    def run_rename(self, **options):
        date = app.eastern.localize(datetime.datetime(2024, 6, 20, 17, 4, 9))
        with patch.object(app, 'write_log'), patch.object(app, 'update_progress_bar'), \
                patch.object(app, 'get_date_taken', return_value=(date, True)), \
                patch.object(app, '__file__', str(self.folder / 'src' / 'app.py')):
            app.rename_files_by_date(str(self.folder), **options)

    def test_tag_and_conversion_together(self):
        self.make_heic()
        self.run_rename(convert_heic=True, tag='Vacation')
        self.assertTrue((self.folder / 'Vacation_ZZZ_2024_06_20_17_1.jpg').exists())
        self.assertFalse((self.folder / 'photo.HEIC').exists())
        self.assertTrue((self.folder / 'original_heics' / 'photo.HEIC').exists())
        self.assertEqual(len(app.find_files(self.folder)), 1)

    def test_default_keeps_heic_format_and_existing_prefix(self):
        self.make_heic()
        self.run_rename()
        self.assertTrue((self.folder / 'ZZZ_2024_06_20_17_1.HEIC').exists())

    def test_minutes_seconds_with_tag_and_conversion(self):
        self.make_heic()
        self.run_rename(convert_heic=True, tag='Vacation', include_minutes_seconds=True)
        self.assertTrue((self.folder / 'Vacation_ZZZ_2024_06_20_17_04_09_1.jpg').exists())
        self.assertTrue((self.folder / 'original_heics' / 'photo.HEIC').exists())

    def test_minutes_seconds_without_tag(self):
        self.make_heic()
        self.run_rename(include_minutes_seconds=True)
        self.assertTrue((self.folder / 'ZZZ_2024_06_20_17_04_09_1.HEIC').exists())

    def test_live_pair_matching_requires_supported_still_and_same_stem(self):
        files = ['IMG_1.HeIc', 'img_1.mOv', 'IMG_10.MOV', 'other.JpG', 'other.mov',
                 'third.JpEg', 'THIRD.MOV', 'fourth.png', 'fourth.mov']
        self.assertEqual(app.find_live_photo_pairs(files), {
            'img_1.mOv': 'IMG_1.HeIc', 'other.mov': 'other.JpG', 'THIRD.MOV': 'third.JpEg',
        })

    def test_jpg_and_jpeg_live_pairs_archive_mov_and_preserve_stills(self):
        originals = {}
        for stem, extension in [('first', '.JPG'), ('second', '.JPEG')]:
            photo = self.folder / (stem + extension)
            with Image.new('RGB', (12, 8), 'blue') as image:
                image.save(photo)
            originals[extension] = photo.read_bytes()
            (self.folder / (stem.upper() + '.mov')).write_bytes(b'live motion')
        (self.folder / 'standalone.MOV').write_bytes(b'real video')
        self.run_rename(keep_live_photo_stills=True, convert_heic=True)
        for extension, original in originals.items():
            remaining = list(self.folder.glob('*' + extension))
            self.assertEqual(len(remaining), 1)
            self.assertEqual(remaining[0].read_bytes(), original)
        archive = self.folder / 'original_live_photo_movs'
        self.assertEqual((archive / 'FIRST.mov').read_bytes(), b'live motion')
        self.assertEqual((archive / 'SECOND.mov').read_bytes(), b'live motion')
        remaining_videos = list(self.folder.glob('*.MOV'))
        self.assertEqual(len(remaining_videos), 1)
        self.assertEqual(remaining_videos[0].read_bytes(), b'real video')
        self.assertFalse((self.folder / 'original_heics').exists())

    def test_jpeg_live_pair_archive_failure_leaves_both_names_unchanged(self):
        photo = self.folder / 'photo.jpeg'
        with Image.new('RGB', (12, 8), 'blue') as image:
            image.save(photo)
        (self.folder / 'photo.mov').write_bytes(b'live motion')
        with patch.object(app, 'archive_original', side_effect=PermissionError('Move denied')):
            self.run_rename(keep_live_photo_stills=True)
        self.assertTrue(photo.exists())
        self.assertEqual((self.folder / 'photo.mov').read_bytes(), b'live motion')

    def test_live_pair_option_off_keeps_both_in_rename_workflow(self):
        self.make_heic()
        (self.folder / 'photo.MOV').write_bytes(b'live motion')
        self.run_rename()
        self.assertEqual(len(app.find_files(self.folder)), 2)
        self.assertTrue((self.folder / 'ZZZ_2024_06_20_17_2.MOV').exists())
        self.assertFalse((self.folder / 'original_live_photo_movs').exists())

    def test_live_pair_archives_motion_but_keeps_unmatched_video(self):
        self.make_heic()
        (self.folder / 'PHOTO.mov').write_bytes(b'live motion')
        (self.folder / 'video.MOV').write_bytes(b'real video')
        self.run_rename(keep_live_photo_stills=True)
        self.assertEqual((self.folder / 'original_live_photo_movs' / 'PHOTO.mov').read_bytes(), b'live motion')
        self.assertTrue((self.folder / 'ZZZ_2024_06_20_17_1.HEIC').exists())
        self.assertEqual((self.folder / 'ZZZ_2024_06_20_17_2.MOV').read_bytes(), b'real video')
        self.assertEqual(len(app.find_files(self.folder)), 2)

    def test_live_pair_with_all_options(self):
        source = self.make_heic()
        original = source.read_bytes()
        (self.folder / 'photo.MOV').write_bytes(b'live motion')
        self.run_rename(keep_live_photo_stills=True, convert_heic=True,
                        tag='Trip', include_minutes_seconds=True)
        self.assertTrue((self.folder / 'Trip_ZZZ_2024_06_20_17_04_09_1.jpg').exists())
        self.assertEqual((self.folder / 'original_heics' / 'photo.HEIC').read_bytes(), original)
        self.assertEqual((self.folder / 'original_live_photo_movs' / 'photo.MOV').read_bytes(), b'live motion')
        self.assertEqual(len(app.find_files(self.folder)), 1)

    def test_live_mov_archive_collision_preserves_existing_file(self):
        self.make_heic()
        (self.folder / 'photo.MOV').write_bytes(b'new motion')
        archive = self.folder / 'original_live_photo_movs'
        archive.mkdir()
        (archive / 'photo.MOV').write_bytes(b'old motion')
        self.run_rename(keep_live_photo_stills=True)
        self.assertEqual((archive / 'photo.MOV').read_bytes(), b'old motion')
        self.assertEqual((archive / 'photo_2.MOV').read_bytes(), b'new motion')

    def test_live_mov_archive_failure_leaves_pair_unchanged(self):
        source = self.make_heic()
        original = source.read_bytes()
        (self.folder / 'photo.MOV').write_bytes(b'live motion')
        with patch.object(app, 'archive_original', side_effect=PermissionError('Move denied')):
            self.run_rename(keep_live_photo_stills=True, convert_heic=True)
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual((self.folder / 'photo.MOV').read_bytes(), b'live motion')
        self.assertEqual(len(app.find_files(self.folder)), 2)

    def test_live_pair_conversion_failure_preserves_both_originals(self):
        source = self.make_heic()
        original = source.read_bytes()
        (self.folder / 'photo.MOV').write_bytes(b'live motion')
        with patch.object(Image.Image, 'save', side_effect=OSError('Disk full')):
            self.run_rename(keep_live_photo_stills=True, convert_heic=True)
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual((self.folder / 'original_live_photo_movs' / 'photo.MOV').read_bytes(), b'live motion')
        self.assertEqual(len(list(self.folder.glob('*.jpg'))), 0)


if __name__ == '__main__':
    unittest.main()
