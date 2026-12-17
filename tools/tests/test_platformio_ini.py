"""Giữ platformio.ini ở gốc room-climate-iot khớp với 2 ini con"""
from __future__ import annotations

import configparser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ROOT_INI = ROOT / "platformio.ini"
FIRMWARE = ROOT / "firmware"

# env ở ini gốc -> (thư mục firmware, env trong ini con)
ENVS = {
    "yolo_uno_gh": ("node_m", "yolo_uno_gh"),
    "node_s": ("node_s", "node_s"),
}
SHARED_KEYS = ("platform", "board", "framework", "monitor_speed", "build_unflags")


def _load(path: Path) -> configparser.ConfigParser:
    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf"), f"{path.name} có BOM: PlatformIO không đọc được"
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=(";",))
    parser.read_string(raw.decode("utf-8"), source=str(path))
    return parser


def _get(parser: configparser.ConfigParser, env: str, key: str) -> str:
    """Giá trị của env, rơi về [env] chung như PlatformIO."""
    for section in (f"env:{env}", "env"):
        if parser.has_option(section, key):
            return parser.get(section, key)
    return ""


def _lines(value: str) -> list[str]:
    return [ln.strip() for ln in value.splitlines() if ln.strip()]


def _defines(value: str) -> list[str]:
    return [f for f in _lines(value) if f.startswith("-D")]


def _includes(value: str) -> list[str]:
    return [f[2:].strip() for f in _lines(value) if f.startswith("-I")]


@pytest.fixture(scope="module")
def root() -> configparser.ConfigParser:
    return _load(ROOT_INI)


@pytest.mark.parametrize("env", sorted(ENVS))
def test_settings_match_child_ini(root, env):
    folder, child_env = ENVS[env]
    child = _load(FIRMWARE / folder / "platformio.ini")
    for key in (*SHARED_KEYS, "lib_deps"):
        assert _lines(_get(root, env, key)) == _lines(_get(child, child_env, key)), key
    assert _defines(_get(root, env, "build_flags")) == _defines(_get(child, child_env, "build_flags"))


@pytest.mark.parametrize("env", sorted(ENVS))
def test_include_dirs_exist_and_cover_own_folder(root, env):
    folder, _ = ENVS[env]
    dirs = _includes(_get(root, env, "build_flags"))
    assert f"firmware/{folder}/include" in dirs
    assert "firmware/common" in dirs
    for d in dirs:
        assert (ROOT / d).is_dir(), d


@pytest.mark.parametrize("env", sorted(ENVS))
def test_src_filter_only_builds_own_sources(root, env):
    folder, _ = ENVS[env]
    assert _get(root, env, "build_src_filter").split() == ["-<*>", f"+<{folder}/src/>"]
    assert (FIRMWARE / folder / "src").is_dir()


@pytest.mark.parametrize("env", sorted(ENVS))
def test_child_ini_paths_and_partitions(root, env):
    folder, child_env = ENVS[env]
    child_dir = FIRMWARE / folder
    child = _load(child_dir / "platformio.ini")
    for d in _includes(_get(child, child_env, "build_flags")):
        assert (child_dir / d).is_dir(), d
    root_part = _get(root, env, "board_build.partitions")
    child_part = _get(child, child_env, "board_build.partitions")
    assert bool(root_part) == bool(child_part)
    if child_part:
        assert (ROOT / root_part).resolve() == (child_dir / child_part).resolve()


def test_project_layout(root):
    assert root.get("platformio", "src_dir") == "firmware"
    assert root.get("platformio", "default_envs") == "yolo_uno_gh"
    assert not (ROOT / "include").exists(), "include/ ở gốc sẽ bị PlatformIO thêm vào mọi env"
    partitions = _get(root, "yolo_uno_gh", "board_build.partitions")
    assert (ROOT / partitions).is_file()
