"""Reversible, per-game ReShade setup. Never load the model DLL as code."""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, IO

import decky

REPOSITORY = "bit-bot-bit/decky-dlssnr-manager"
MODEL_NAME = "nvngx_dlssnr.dll"
MANIFEST_VERSION = 1
# This pinned upstream extractor supports 310.8.0, not PengVIn's newer model.
MODEL_URL = ("https://github.com/RankFTW/rhi-repo/releases/download/"
             "dlssnr-310.8.0/nvngx_dlssnr_310.8.0.zip")
ZIP_HASH = "388c0a7912e15ec911b9c9e11a692142b11fe387ddf2b637d8c358138fffb3ac"
DLL_HASH = "e16bcf15e16e13f527491cdf7845b2fe6521a738d8f7c9c721866a8496e1fc8e"
PACK_HASH = "2b41c888cf4155b8958c665ba64018ab0bd25c85fc71a2b6db86d0d04d1f7fbd"
DLL_SIZE = 165840496
ZIP_SIZE = 109425288
INI = "dlssnr-amd.ini"
MODEL_SETTINGS = {"ApplyModel", "WorkingScale", "Passes", "Intensity"}
RANGES = {"ExposureBias": (-8, 8), "Contrast": (.5, 2), "Saturation": (.05, 2),
          "WorkingScale": (.25, 1), "Intensity": (0, 2)}
CHOICES = {"ApplyModel": {"true", "false"}, "Enabled": {"0", "1"}, "Sound": {"0", "1"},
           "Passes": {"1", "2"}, "Exposure": {"auto", "off", "fixed"},
           "Curve": {"none", "neutral", "reinhard", "filmic", "gt", "aces", "agx"}}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def unescape_vdf(value: str) -> str:
    return re.sub(r'\\(["\\])', r'\1', value)


def vdf_value(text: str, key: str) -> str:
    match = re.search(rf'"{re.escape(key)}"\s+"((?:\\.|[^"\\])*)"', text)
    return unescape_vdf(match.group(1)) if match else ""


def pe_architecture(path: Path) -> str | None:
    try:
        with path.open("rb") as source:
            if source.read(2) != b"MZ":
                return None
            source.seek(0x3C)
            offset = struct.unpack("<I", source.read(4))[0]
            source.seek(offset)
            if source.read(4) != b"PE\0\0":
                return None
            machine = struct.unpack("<H", source.read(2))[0]
    except (OSError, struct.error):
        return None
    return {0x14C: "x86", 0x8664: "x86_64"}.get(machine)


def verified_copy(stream: IO[bytes], destination: Path, size: int, expected: str) -> None:
    with destination.open("xb") as output:
        remaining = size
        while remaining:
            block = stream.read(min(remaining, 1024 * 1024))
            if not block:
                break
            output.write(block)
            remaining -= len(block)
        if remaining or stream.read(1):
            raise ValueError("Unexpected size: incomplete or incompatible file")
    if sha256(destination) != expected:
        raise ValueError("SHA-256 mismatch: damaged or incompatible file")


def stage_model(work: Path, supplied: str, download: bool) -> Path:
    dll = work / MODEL_NAME
    if download:
        source = work / "model.zip"
        with urllib.request.urlopen(MODEL_URL, timeout=60) as response:
            verified_copy(response, source, ZIP_SIZE, ZIP_HASH)
    else:
        source = Path(supplied).expanduser()
        if not source.is_file():
            raise ValueError("Choose a local 310.8.0 DLL or ZIP")
        if source.name.casefold() == MODEL_NAME:
            with source.open("rb") as stream:
                verified_copy(stream, dll, DLL_SIZE, DLL_HASH)
            return dll
        if source.suffix.casefold() != ".zip":
            raise ValueError("Choose nvngx_dlssnr.dll or a ZIP containing it")
    with zipfile.ZipFile(source) as archive:
        matches = [item for item in archive.infolist()
                   if Path(item.filename).name.casefold() == MODEL_NAME and not item.is_dir()]
        if len(matches) != 1:
            raise ValueError("The ZIP must contain exactly one nvngx_dlssnr.dll")
        with archive.open(matches[0]) as stream:
            verified_copy(stream, dll, DLL_SIZE, DLL_HASH)
    return dll


@contextmanager
def atomic_file(path: Path):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        yield temp
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def game_path(directory: Path, relative: str) -> Path:
    path = directory / relative
    if directory not in path.parents or ".." in path.parts or path.resolve() != path:
        raise ValueError(f"Not a regular game path: {relative}")
    return path


def latest_release(current: str) -> dict[str, Any]:
    url = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
    try:
        with urllib.request.urlopen(url, timeout=15) as response:
            release = json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return {"message": "No stable GitHub release published yet."}
        raise
    tag = release["tag_name"]
    if release["draft"] or release["prerelease"] or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("Not a stable plugin release")
    version = tag[1:]
    if tuple(map(int, version.split("."))) <= tuple(map(int, current.split("."))):
        return {"message": f"Up to date ({current})."}
    filename = f"decky-dlssnr-manager-{tag}.zip"
    for asset in release["assets"]:
        if asset["name"] != filename:
            continue
        digest = asset.get("digest") or ""
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest) or not 0 < asset["size"] <= 128 * 1024**2:
            raise ValueError("Invalid release size or missing GitHub SHA-256")
        return {"version": version, "hash": digest[7:], "size": asset["size"],
                "url": f"https://github.com/{REPOSITORY}/releases/download/{tag}/{filename}"}
    raise ValueError("Release does not contain a Decky ZIP")


def verify_update(path: Path, version: str) -> None:
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        prefix = "decky-dlssnr-manager/"
        if len(set(names)) != len(names) or any(
            not n.startswith(prefix) or ".." in Path(n).parts or "\\" in n for n in names
        ):
            raise ValueError("Unexpected plugin ZIP layout")
        if (json.loads(archive.read(prefix + "plugin.json"))["name"] != "DLSSNR Manager"
                or json.loads(archive.read(prefix + "package.json"))["version"] != version
                or prefix + "dist/index.js" not in names or prefix + "main.py" not in names
                or archive.testzip() is not None):
            raise ValueError("Incomplete or mismatched plugin update")


class Plugin:
    def __init__(self):
        self._lock = asyncio.Lock()

    def _root(self) -> Path:
        return Path(decky.DECKY_PLUGIN_DIR).resolve()

    def _data(self) -> Path:
        root = Path(decky.DECKY_PLUGIN_RUNTIME_DIR).resolve()
        root.mkdir(parents=True, exist_ok=True)
        return root

    def _manifest_path(self, appid: str) -> Path:
        if not re.fullmatch(r"[0-9]+", appid):
            raise ValueError("invalid Steam app ID")
        path = self._data() / "installs" / f"{appid}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def _read_manifest(self, appid: str) -> dict[str, Any] | None:
        path = self._manifest_path(appid)
        if not path.is_file():
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
        if value.get("format") != MANIFEST_VERSION or value.get("appid") != appid:
            raise ValueError("Invalid install record; refusing to overwrite it")
        return value

    def _save_manifest(self, manifest: dict[str, Any]) -> None:
        with atomic_file(self._manifest_path(manifest["appid"])) as temp:
            temp.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    def _steam_roots(self) -> list[Path]:
        home = Path(decky.DECKY_USER_HOME).expanduser()
        candidates = [home / ".local/share/Steam", home / ".steam/steam", home / ".steam/root"]
        roots: list[Path] = []
        for candidate in candidates:
            resolved = candidate.resolve()
            if resolved.is_dir() and resolved not in roots:
                roots.append(resolved)
        for root in list(roots):
            file = root / "steamapps/libraryfolders.vdf"
            if not file.is_file():
                continue
            for encoded in re.findall(r'"path"\s+"((?:\\.|[^"\\])*)"', file.read_text(encoding="utf-8", errors="replace")):
                path = Path(unescape_vdf(encoded)).expanduser().resolve()
                if path.is_dir() and path not in roots:
                    roots.append(path)
        return roots

    def _games(self) -> list[dict[str, Any]]:
        found: dict[str, dict[str, Any]] = {}
        for root in self._steam_roots():
            apps = root / "steamapps"
            if not apps.is_dir():
                continue
            for manifest in apps.glob("appmanifest_*.acf"):
                text = manifest.read_text(encoding="utf-8", errors="replace")
                appid = vdf_value(text, "appid")
                install_dir = vdf_value(text, "installdir")
                name = vdf_value(text, "name")
                game = (apps / "common" / install_dir).resolve()
                if appid.isascii() and appid.isdigit() and name and game.is_dir() and str(game).startswith(str((apps / "common").resolve()) + os.sep):
                    found[appid] = {"appid": appid, "name": name, "install_dir": str(game)}
        return sorted(found.values(), key=lambda game: game["name"].casefold())

    def _game(self, appid: str) -> dict[str, Any]:
        if not appid.isdigit():
            raise ValueError("invalid Steam app ID")
        for game in self._games():
            if game["appid"] == appid:
                return game
        raise ValueError("installed Steam game was not found")

    def _targets(self, game: dict[str, Any]) -> list[dict[str, str]]:
        root = Path(game["install_dir"]).resolve()
        result: list[dict[str, str]] = []
        ignored = ("crashreport", "easyanticheat", "eac", "uninstall", "setup", "launcher", "redist")
        for executable in root.rglob("*.[eE][xX][eE]"):
            if len(result) >= 80:
                break
            lowered = executable.name.casefold()
            if any(token in lowered for token in ignored) or executable.is_symlink() or not executable.is_file():
                continue
            architecture = pe_architecture(executable)
            if not architecture:
                continue
            directory = executable.parent.resolve()
            if root != directory and root not in directory.parents:
                continue
            result.append({"exe": str(executable), "directory": str(directory), "architecture": architecture})
        return sorted(result, key=lambda item: item["exe"].casefold())

    def _target(self, appid: str, exe: str) -> tuple[dict[str, Any], dict[str, str]]:
        game = self._game(appid)
        target = next((item for item in self._targets(game) if item["exe"] == exe), None)
        if not target:
            raise ValueError("select an executable reported by this plugin")
        return game, target

    def _runtime(self, gpu: str, architecture: str) -> Path:
        if gpu not in {"rdna3", "rdna4"}:
            raise ValueError("Select RDNA 3 or RDNA 4")
        root = self._root() / "runtime"
        bits = 64 if architecture == "x86_64" else 32
        required = [root / architecture / "reshade/dxgi.dll",
                    root / gpu / architecture / f"reshade/dlssnr_amd.addon{bits}",
                    root / gpu / "dlssnr-amd/shaders/shader-constants.txt",
                    root / "model-tools/extract_model.sh", root / "ini/dlssnr-amd-addon.ini"]
        if not all(path.exists() for path in required):
            raise ValueError("the plugin runtime is incomplete; install a release build, not a source checkout")
        return root

    def _settings(self, directory: Path, changes: dict[str, str] | None = None) -> dict[str, str]:
        # Edit only known values in their own section. Preserve the upstream help,
        # unrelated keys, and [DlssNr]/[Log] Enabled when toggling preprocessing.
        path = game_path(directory, INI)
        if not path.is_file() and changes is None:
            return {}
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        values = {}
        section = ""
        for i, line in enumerate(lines):
            if line.strip().startswith("["):
                section = line.strip()
            key, sep, value = line.partition("=")
            key = key.strip()
            if not sep or (key not in CHOICES and key not in RANGES):
                continue
            if section != ("[DlssNr]" if key in MODEL_SETTINGS else "[Preprocess]"):
                continue
            if changes and key in changes:
                value = str(changes[key]).strip()
                if key in CHOICES and value not in CHOICES[key]:
                    raise ValueError(f"Unsupported {key}")
                if key in RANGES:
                    low, high = RANGES[key]
                    if not low <= float(value) <= high:
                        raise ValueError(f"{key} is out of range")
                    value = str(float(value))
                lines[i] = f"{key}={value}\n"
            values[key] = value.strip()
        if changes:
            if set(changes) - values.keys():
                raise ValueError("Unsupported or missing NR setting")
            with atomic_file(path) as temp:
                temp.write_text("".join(lines), encoding="utf-8")
        return values

    def _extract_model(self, runtime: Path, work: Path, supplied: str, download: bool) -> Path:
        source = stage_model(work, supplied, download)
        output = work / "dlssnr.bin"
        completed = subprocess.run(
            ["bash", str(runtime / "model-tools/extract_model.sh"), str(source), str(output)],
            env={**os.environ, "TMPDIR": str(work), "PYTHONDONTWRITEBYTECODE": "1"},
            text=True, capture_output=True, timeout=600, check=False,
        )
        if completed.returncode or not output.is_file():
            raise ValueError("Model extraction failed: " + (completed.stderr.strip() or "check disk space"))
        if sha256(output) != PACK_HASH:
            raise ValueError("Extracted model failed verification")
        return output

    def _install(self, appid: str, exe: str, model_path: str, backup_replace: bool,
                 gpu: str, download: bool) -> dict[str, Any]:
        if self._read_manifest(appid):
            raise ValueError("This game is already managed; remove it first or change settings")
        game, target = self._target(appid, exe)
        runtime = self._runtime(gpu, target["architecture"])
        directory = Path(target["directory"])
        assets = {}
        arch = target["architecture"]
        for folder in (runtime / arch / "reshade", runtime / gpu / arch / "reshade", runtime / gpu / "dlssnr-amd"):
            prefix = Path("dlssnr-amd") if folder.name == "dlssnr-amd" else Path()
            for source in folder.rglob("*"):
                if source.is_file():
                    assets[str(prefix / source.relative_to(folder))] = source
        assets[INI] = runtime / "ini/dlssnr-amd-addon.ini"
        with tempfile.TemporaryDirectory(dir=self._data()) as scratch:
            work = Path(scratch)
            assets["dlssnr-amd/dlssnr.bin"] = work / "dlssnr.bin"
            for relative in assets:
                if game_path(directory, relative).exists() and backup_replace is not True:
                    raise ValueError(f"{relative} already exists. Enable backup and replace or remove it first.")
            self._extract_model(runtime, work, model_path, download)
            self._target(appid, exe)  # The library may have changed during extraction.
            backup = None
            if backup_replace is True:
                parent = self._data() / "backups" / appid
                parent.mkdir(parents=True, exist_ok=True)
                backup = Path(tempfile.mkdtemp(dir=parent))
            files = []
            manifest = {"format": MANIFEST_VERSION, "appid": appid, "name": game["name"],
                        "directory": str(directory), "exe": exe, "architecture": target["architecture"],
                        "gpu": gpu, "files": files, "backup": str(backup) if backup else None}
            try:
                for relative, source in assets.items():
                    path = game_path(directory, relative)
                    if path.exists():
                        if not backup or not path.is_file():
                            raise ValueError(f"Cannot replace {relative}")
                        saved = backup / relative
                        saved.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(path, saved)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with atomic_file(path) as temp:
                        shutil.copy2(source, temp)
                        digest = sha256(temp)
                    files.append({"path": relative, "sha256": digest})
                self._save_manifest(manifest)
            except Exception:
                self._remove_files(manifest)
                raise
        return {"message": "Installed. Restart the game.", "launch_option": 'WINEDLLOVERRIDES="dxgi=n,b" %command%'}

    def _remove_files(self, manifest: dict[str, Any]) -> dict[str, Any]:
        directory = Path(manifest["directory"])
        backup = Path(manifest["backup"]) if manifest.get("backup") else None
        removed, preserved, restored = [], [], []
        for entry in reversed(manifest["files"]):
            relative = entry["path"]
            path = game_path(directory, relative)
            if path.exists() and (not path.is_file() or sha256(path) != entry["sha256"]):
                preserved.append(relative)
                continue
            if backup and (backup / relative).is_file():
                path.parent.mkdir(parents=True, exist_ok=True)
                with atomic_file(path) as temp:
                    shutil.copy2(backup / relative, temp)
                restored.append(relative)
            elif path.exists():
                path.unlink()
                removed.append(relative)
        return {"message": "Removed managed files.", "removed": removed, "preserved": preserved,
                "restored": restored}

    def _version(self) -> str:
        return json.loads((self._root() / "package.json").read_text(encoding="utf-8"))["version"]

    async def _main(self) -> None:
        (self._data() / "update.zip").unlink(missing_ok=True)

    async def check_update(self) -> dict[str, Any]:
        return await asyncio.to_thread(latest_release, self._version())

    def _prepare_update(self, version: str) -> dict[str, str]:
        # Decky uninstalls the previous plugin before checking the ZIP hash. Stage
        # and verify it first, then let Decky prompt, check it again and reload.
        info = latest_release(self._version())
        if not version or info.get("version") != version:
            raise ValueError("Release changed. Check for updates again.")
        destination = self._data() / "update.zip"
        with tempfile.TemporaryDirectory(dir=self._data()) as scratch:
            path = Path(scratch) / "update.zip"
            with urllib.request.urlopen(info["url"], timeout=60) as response:
                verified_copy(response, path, info["size"], info["hash"])
            verify_update(path, version)
            path.replace(destination)
        return {"artifact": "file://" + str(destination), "version": version, "hash": info["hash"]}

    async def prepare_update(self, version: str) -> dict[str, str]:
        async with self._lock:
            return await asyncio.to_thread(self._prepare_update, version)

    async def list_games(self) -> dict[str, Any]:
        return {"games": await asyncio.to_thread(self._games), "version": self._version(),
                "home": decky.DECKY_USER_HOME}

    async def install(self, appid: str, exe: str, model_path: str, backup_replace: bool,
                      anti_cheat_acknowledged: bool, gpu: str = "rdna4", download: bool = False) -> dict[str, Any]:
        if anti_cheat_acknowledged is not True:
            raise ValueError("Confirm this is an offline game with no anti-cheat")
        async with self._lock:
            return await asyncio.to_thread(self._install, appid, exe, model_path, backup_replace, gpu, download is True)

    async def remove(self, appid: str) -> dict[str, Any]:
        async with self._lock:
            manifest = self._read_manifest(appid)
            if not manifest:
                raise ValueError("No managed installation exists for this game")
            result = await asyncio.to_thread(self._remove_files, manifest)
            self._manifest_path(appid).unlink()
            return result

    def _status(self, appid: str) -> dict[str, Any]:
        manifest = self._read_manifest(appid)
        if not manifest:
            return {"installed": False, "targets": self._targets(self._game(appid))}
        directory = Path(manifest["directory"])
        integrity = all((path := game_path(directory, entry["path"])).is_file()
                        and sha256(path) == entry["sha256"] for entry in manifest["files"])
        return {"installed": True, "manifest": manifest, "integrity": integrity,
                "settings": self._settings(directory)}

    async def get_status(self, appid: str) -> dict[str, Any]:
        async with self._lock:
            return await asyncio.to_thread(self._status, appid)

    async def save_settings(self, appid: str, settings: dict[str, Any]) -> dict[str, Any]:
        async with self._lock:
            manifest = self._read_manifest(appid)
            if not manifest or not isinstance(settings, dict) or not settings:
                raise ValueError("Choose settings for an installed game")
            directory = Path(manifest["directory"])
            entry = next(item for item in manifest["files"] if item["path"] == INI)
            path = game_path(directory, INI)
            # Never claim ownership of an INI that the user edited outside Decky.
            managed = sha256(path) == entry["sha256"]
            previous = path.read_bytes()
            values = self._settings(directory, settings)
            if managed:
                try:
                    entry["sha256"] = sha256(path)
                    self._save_manifest(manifest)
                except Exception:
                    with atomic_file(path) as temp:
                        temp.write_bytes(previous)
                    raise
            return {"settings": values}
