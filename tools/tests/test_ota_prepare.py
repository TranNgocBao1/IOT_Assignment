"""Test tools/ota_prepare.py: đổi FW_VERSION ở 2 ini, build, in checksum (không build thật)."""
from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent
ROOT = TOOLS.parent
_spec = importlib.util.spec_from_file_location("ota_prepare", TOOLS / "ota_prepare.py")
op = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = op
_spec.loader.exec_module(op)

ROOT_INI = ROOT / "platformio.ini"
CHILD_INI = ROOT / "firmware" / "node_m" / "platformio.ini"
SAMPLE = (
    "[env:yolo_uno_gh]\n"
    "build_flags =\n"
    "    -DFW_TITLE=\\\"glass-home-node-m\\\"\n"
    "    -DFW_VERSION=\\\"2.0.0\\\"\n"
    "    -DCORE_DEBUG_LEVEL=1\n"
)


# ------------------------------------------------------------ hàm thuần ------
def test_read_title_and_version_from_sample():
    assert op.read_title(SAMPLE) == "glass-home-node-m"
    assert op.read_version(SAMPLE) == "2.0.0"


def test_set_version_changes_only_that_value_and_keeps_input():
    out = op.set_version(SAMPLE, "2.0.1")
    assert op.read_version(out) == "2.0.1"
    assert SAMPLE.count("2.0.0") == 1          # chuỗi gốc không đổi (bất biến)
    assert out.replace("2.0.1", "2.0.0") == SAMPLE


@pytest.mark.parametrize("bad", ["", "2.0", "v2.0.1", "2.0.1-rc", "2.0.1\"", "2..1", " 2.0.1"])
def test_set_version_rejects_bad_version(bad):
    with pytest.raises(ValueError):
        op.set_version(SAMPLE, bad)


@pytest.mark.parametrize("text", ["[env]\nbuild_flags =\n", SAMPLE + "    -DFW_VERSION=\\\"9.9.9\\\"\n"])
def test_set_version_needs_exactly_one_define(text):
    with pytest.raises(ValueError):
        op.set_version(text, "2.0.1")
    with pytest.raises(ValueError):
        op.read_version(text)


def test_package_name():
    assert op.package_name("glass-home-node-m", "2.0.1") == "glass-home-node-m-2.0.1.bin"


def test_summary_lists_what_coreiot_needs(tmp_path):
    data = b"\x01" * 5000
    sha = hashlib.sha256(data).hexdigest()
    text = op.format_summary("glass-home-node-m", "2.0.1", tmp_path / "a.bin", len(data), sha)
    for part in ("glass-home-node-m", "2.0.1", "SHA256", sha, "5000", "chunk"):
        assert part in text
    assert "2 chunk" in text                    # 5000 byte = 2 chunk 4096


# ------------------------------------------------------------ ini thật -------
def test_real_inis_agree_on_title_and_version():
    root, child = ROOT_INI.read_text("utf-8"), CHILD_INI.read_text("utf-8")
    assert op.read_title(root) == op.read_title(child) == "glass-home-node-m"
    assert op.read_version(root) == op.read_version(child)
    assert op.VERSION_RE.fullmatch(op.read_version(root))


@pytest.mark.parametrize("path", [ROOT_INI, CHILD_INI])
def test_set_version_on_real_ini_only_touches_one_line(path):
    text = path.read_text("utf-8")
    out = op.set_version(text, "7.8.9")
    diff = [(a, b) for a, b in zip(text.splitlines(), out.splitlines()) if a != b]
    assert len(diff) == 1 and "7.8.9" in diff[0][1]


# ------------------------------------------------------------ main -----------
class FakeRunner:
    """Thay subprocess: ghi lại lệnh, tạo firmware.bin giả nếu build thành công."""

    def __init__(self, root: Path, code: int = 0, data: bytes = b"firmware"):
        self.root, self.code, self.data, self.calls = root, code, data, []

    def __call__(self, cmd, cwd):
        self.calls.append((list(cmd), Path(cwd)))
        if self.code == 0:
            out = self.root / ".pio" / "build" / "yolo_uno_gh"
            out.mkdir(parents=True, exist_ok=True)
            (out / "firmware.bin").write_bytes(self.data)
        return self.code


@pytest.fixture
def project(tmp_path):
    (tmp_path / "firmware" / "node_m").mkdir(parents=True)
    root_ini = tmp_path / "platformio.ini"
    child_ini = tmp_path / "firmware" / "node_m" / "platformio.ini"
    root_ini.write_text(SAMPLE, "utf-8")
    child_ini.write_text("; con\n" + SAMPLE, "utf-8")
    return tmp_path, (root_ini, child_ini)


def run_main(project, argv, runner=None):
    root, inis = project
    runner = runner or FakeRunner(root)
    code = op.main(argv, root=root, inis=inis, runner=runner, pio="pio")
    return code, runner


def test_main_updates_both_inis_builds_and_saves_named_copy(project, capsys):
    code, runner = run_main(project, ["2.0.1"])
    root, inis = project
    assert code == 0
    assert all(op.read_version(p.read_text("utf-8")) == "2.0.1" for p in inis)
    assert runner.calls == [(["pio", "run", "-e", "yolo_uno_gh"], root)]
    pkg = root / ".pio" / "ota" / "glass-home-node-m-2.0.1.bin"
    assert pkg.read_bytes() == b"firmware"
    out = capsys.readouterr().out
    assert hashlib.sha256(b"firmware").hexdigest() in out and str(pkg) in out


def test_main_upload_port_adds_upload_target(project):
    code, runner = run_main(project, ["2.0.0", "--upload-port", "COM9"])
    assert code == 0
    assert runner.calls[0][0] == ["pio", "run", "-e", "yolo_uno_gh", "-t", "upload", "--upload-port", "COM9"]


def test_main_dry_run_writes_nothing(project, capsys):
    root, inis = project
    before = [p.read_text("utf-8") for p in inis]
    code, runner = run_main(project, ["2.0.1", "--dry-run"])
    assert code == 0 and runner.calls == []
    assert [p.read_text("utf-8") for p in inis] == before
    assert "2.0.0 -> 2.0.1" in capsys.readouterr().out


def test_main_rejects_bad_version_without_writing(project):
    root, inis = project
    before = [p.read_text("utf-8") for p in inis]
    code, runner = run_main(project, ["2.0"])
    assert code == 2 and runner.calls == []
    assert [p.read_text("utf-8") for p in inis] == before


def test_main_refuses_when_inis_disagree(project):
    root, inis = project
    inis[1].write_text(op.set_version(SAMPLE, "1.0.0"), "utf-8")
    code, runner = run_main(project, ["2.0.1"])
    assert code == 2 and runner.calls == []
    assert op.read_version(inis[0].read_text("utf-8")) == "2.0.0"


def test_main_warns_when_version_unchanged(project, capsys):
    code, _ = run_main(project, ["2.0.0", "--no-build"])
    assert code == 0
    assert "TRUNG" in capsys.readouterr().out.upper()


def test_main_build_failure_returns_1_and_no_package(project):
    root, _ = project
    code, _ = run_main(project, ["2.0.1"], FakeRunner(root, code=1))
    assert code == 1
    assert not (root / ".pio" / "ota").exists()


def test_main_no_build_skips_runner(project):
    code, runner = run_main(project, ["2.0.1", "--no-build"])
    assert code == 0 and runner.calls == []


def test_main_force_realigns_disagreeing_inis(project):
    root, inis = project
    inis[1].write_text(op.set_version(SAMPLE, "1.0.0"), "utf-8")
    code, _ = run_main(project, ["2.0.1", "--force", "--no-build"])
    assert code == 0
    assert all(op.read_version(p.read_text("utf-8")) == "2.0.1" for p in inis)


def test_write_all_rolls_back_when_second_write_fails(project, monkeypatch):
    root, inis = project
    before = [p.read_bytes() for p in inis]
    real_replace = op.os.replace
    calls = []

    def flaky(src, dst):
        calls.append(dst)
        if len(calls) == 2:
            raise OSError("disk full")
        return real_replace(src, dst)

    monkeypatch.setattr(op.os, "replace", flaky)
    with pytest.raises(OSError):
        op.write_all(inis, [b.decode().replace("2.0.0", "2.0.1").encode() for b in before])
    monkeypatch.setattr(op.os, "replace", real_replace)
    assert [p.read_bytes() for p in inis] == before
    assert not list(inis[0].parent.glob("*.tmp")) and not list(inis[1].parent.glob("*.tmp"))


def test_main_upload_failure_message_mentions_upload(project, capsys):
    root, _ = project
    code, _ = run_main(project, ["2.0.1", "--upload-port", "COM9"], FakeRunner(root, code=1))
    assert code == 1 and "LOI: build/upload that bai" in capsys.readouterr().out
