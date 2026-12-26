import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch
import zipfile

sys.modules['decky'] = ModuleType('decky')
import main

ROOT = Path(__file__).resolve().parents[1]
VERSION = json.loads((ROOT / 'package.json').read_text())['version']
ZIP = ROOT / f'release/decky-dlssnr-manager-v{VERSION}.zip'


class PluginTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        main.decky.DECKY_USER_HOME = str(self.home)
        main.decky.DECKY_PLUGIN_DIR = str(ROOT)
        main.decky.DECKY_PLUGIN_RUNTIME_DIR = str(self.home / 'data')
        steam = self.home / '.steam/steam/steamapps'
        steam.mkdir(parents=True)
        library = self.home / 'Игры'
        (steam / 'libraryfolders.vdf').write_text(f'"path" "{library}"')
        self.game = library / 'steamapps/common/Test'
        self.game.mkdir(parents=True)
        (library / 'steamapps/appmanifest_42.acf').write_text(
            '"appid" "42"\n"name" "Тест"\n"installdir" "Test"')
        self.exe = self.game / 'Game.EXE'
        # Use the actual packaged PE headers instead of depending on Wine.
        shutil.copyfile(ROOT / 'runtime/x86_64/reshade/dxgi.dll', self.exe)
        self.plugin = main.Plugin()
        self.ini = self.game / main.INI

    async def install_fixture(self):
        def extract(runtime, work, supplied, download):
            (work / 'dlssnr.bin').write_bytes(b'test fixture, not model data')
        with patch.object(self.plugin, '_extract_model', side_effect=extract):
            return await self.plugin.install('42', str(self.exe), '', True, True, 'rdna3', True)

    async def test_library_and_install_guards(self):
        self.assertEqual((await self.plugin.list_games())['games'][0]['name'], 'Тест')
        self.assertEqual((await self.plugin.get_status('42'))['targets'][0]['architecture'], 'x86_64')
        with patch('urllib.request.urlopen') as fetch:
            with self.assertRaisesRegex(ValueError, 'offline'):
                await self.plugin.install('42', str(self.exe), '', False, False, 'rdna3', True)
            with self.assertRaises(ValueError):
                await self.plugin.get_status('../42')
            self.ini.touch()
            with self.assertRaisesRegex(ValueError, 'already exists'):
                await self.plugin.install('42', str(self.exe), '', False, True, 'rdna4', True)
            (self.game / 'dlssnr-amd').symlink_to(self.home)
            with self.assertRaisesRegex(ValueError, 'regular game path'):
                await self.plugin.install('42', str(self.exe), '', True, True, 'rdna3', True)
            fetch.assert_not_called()

    async def test_settings_integrity_and_safe_removal(self):
        self.ini.write_text('original')
        (self.game / 'unrelated').mkdir()
        await self.install_fixture()
        self.assertTrue((self.game / 'dlssnr_amd.addon64').is_file())
        self.assertEqual(main.sha256(self.game / 'dlssnr_amd.addon64'),
                         main.sha256(ROOT / 'runtime/rdna3/x86_64/reshade/dlssnr_amd.addon64'))
        await self.plugin.save_settings('42', {'Enabled': '1', 'ApplyModel': 'false', 'WorkingScale': '.5'})
        status = await self.plugin.get_status('42')
        self.assertTrue(status['integrity'])
        self.assertEqual(status['settings']['WorkingScale'], '0.5')
        self.assertIn('[DlssNr]\nEnabled=true\nApplyModel=false', self.ini.read_text())
        for bad in ({'Intensity': 'nan'}, {'Passes': '3'}, {'Contrast': '0'}, {'foo': 'bar'}):
            with self.assertRaises(ValueError):
                await self.plugin.save_settings('42', bad)
        (self.game / 'ReShade.ini').write_text('external change')
        result = await self.plugin.remove('42')
        self.assertEqual(result['preserved'], ['ReShade.ini'])
        self.assertEqual(self.ini.read_text(), 'original')
        self.assertFalse((self.game / 'dxgi.dll').exists())
        self.assertTrue((self.game / 'unrelated').is_dir())

    async def test_manifest_failure_restores_even_identical_backup(self):
        dll = self.game / 'dxgi.dll'
        shutil.copyfile(self.exe, dll)
        with patch.object(self.plugin, '_save_manifest', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                await self.install_fixture()
        self.assertEqual(main.sha256(self.exe), main.sha256(dll))
        self.assertFalse(self.ini.exists())
        self.assertFalse((self.game / 'dlssnr-amd/dlssnr.bin').exists())

    def test_bad_zip_and_hash_do_not_reach_extractor(self):
        source = self.home / 'bad.zip'
        with zipfile.ZipFile(source, 'w') as archive:
            archive.writestr(main.MODEL_NAME, b'x')
            archive.writestr('folder/NVNGX_DLSSNR.DLL', b'x')
        with self.assertRaisesRegex(ValueError, 'exactly one'):
            main.stage_model(self.home, str(source), False)
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            main.verified_copy(io.BytesIO(b'x'), self.home / 'bad', 1, '0' * 64)
        with self.assertRaisesRegex(ValueError, 'size'):
            main.verified_copy(io.BytesIO(b'xy'), self.home / 'long', 1, '0' * 64)

    def test_decky_zip_layout_and_architectures(self):
        main.verify_update(ZIP, VERSION)
        with zipfile.ZipFile(ZIP) as archive:
            names = archive.namelist()
            self.assertEqual([n for n in names if n.endswith('/plugin.json')], ['decky-dlssnr-manager/plugin.json'])
            self.assertFalse(any(Path(n).name.lower() in (main.MODEL_NAME, 'dlssnr.bin') for n in names))
            archive.extractall(self.home)
        path = self.home / 'decky-dlssnr-manager/runtime'
        for gpu in ('rdna3', 'rdna4'):
            self.assertTrue(list((path / gpu).rglob('*.spv')))
            for arch, bits in [('x86', 32), ('x86_64', 64)]:
                self.assertEqual(main.pe_architecture(path / arch / 'reshade/dxgi.dll'), arch)
                self.assertEqual(main.pe_architecture(path / gpu / arch / f'reshade/dlssnr_amd.addon{bits}'), arch)

    async def test_update_staging_and_downgrade_guard(self):
        digest = main.sha256(ZIP)
        release = {'tag_name': f'v{VERSION}', 'draft': False, 'prerelease': False, 'assets': [
            {'name': ZIP.name, 'digest': f'sha256:{digest}', 'size': ZIP.stat().st_size}]}
        def fetch(url, timeout):
            if url == f'https://api.github.com/repos/{main.REPOSITORY}/releases/latest':
                return io.BytesIO(json.dumps(release).encode())
            self.assertEqual(url, f'https://github.com/{main.REPOSITORY}/releases/download/v{VERSION}/{ZIP.name}')
            return ZIP.open('rb')
        with patch('urllib.request.urlopen', side_effect=fetch):
            self.assertNotIn('version', main.latest_release('99.0.0'))
            self.assertNotIn('version', await self.plugin.check_update())
            with patch.object(self.plugin, '_version', return_value='0.1.0'):
                self.assertEqual((await self.plugin.check_update())['version'], VERSION)
                with self.assertRaises(ValueError):
                    await self.plugin.prepare_update('9.9.9')
                update = await self.plugin.prepare_update(VERSION)
                staged = Path(update['artifact'].removeprefix('file://'))
                self.assertEqual(main.sha256(staged), digest)
                await self.plugin._main()
                self.assertFalse(staged.exists())
                release['assets'][0]['digest'] = 'sha256:' + '0' * 64
                with self.assertRaisesRegex(ValueError, 'SHA-256'):
                    await self.plugin.prepare_update(VERSION)
                self.assertFalse(staged.exists())
