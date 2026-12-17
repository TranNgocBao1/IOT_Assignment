"""ota_prepare.py — Chuẩn bị gói OTA cho Node M trong 1 lệnh."""
from __future__ import annotations

import argparse
import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Sequence

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
INIS = (ROOT / "platformio.ini", ROOT / "firmware" / "node_m" / "platformio.ini")
ENV = "yolo_uno_gh"
CHUNK = 4096   # OTA_CHUNK_SIZE trong firmware/node_m/include/config.h

VERSION_RE = re.compile(r"\d+\.\d+\.\d+")
_VERSION_DEF = re.compile(r'(-DFW_VERSION=\\")([^"\\]*)(\\")')
_TITLE_DEF = re.compile(r'-DFW_TITLE=\\"([^"\\]*)\\"')

Runner = Callable[[Sequence[str], Path], int]


def _load_checksum_module():
    spec = importlib.util.spec_from_file_location("ota_checksum", TOOLS / "ota_checksum.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- hàm thuần --
def _one(pattern: re.Pattern, text: str, what: str) -> re.Match:
    found = list(pattern.finditer(text))
    if len(found) != 1:
        raise ValueError(f"can dung 1 dong {what}, tim thay {len(found)}")
    return found[0]


def read_version(text: str) -> str:
    return _one(_VERSION_DEF, text, "-DFW_VERSION").group(2)


def read_title(text: str) -> str:
    return _one(_TITLE_DEF, text, "-DFW_TITLE").group(1)


def set_version(text: str, version: str) -> str:
    """Trả về bản ini mới với FW_VERSION = version (không sửa chuỗi vào)."""
    if not VERSION_RE.fullmatch(version):
        raise ValueError(f"version '{version}' phai co dang X.Y.Z, vd 2.0.1")
    m = _one(_VERSION_DEF, text, "-DFW_VERSION")
    return text[: m.start(2)] + version + text[m.end(2):]


def package_name(title: str, version: str) -> str:
    return f"{title}-{version}.bin"


def format_summary(title: str, version: str, path: Path, size: int, sha256: str) -> str:
    chunks = -(-size // CHUNK)
    return "\n".join([
        "Goi OTA san sang. Upload DUNG file nay, KHONG build lai truoc khi upload:",
        f"  file     : {path}",
        f"  size     : {size} byte = {chunks} chunk {CHUNK} byte",
        "CoreIOT > Advanced features > OTA updates > + (Add package):",
        f"  Title    : {title}",
        f"  Version  : {version}",
        "  Type     : Firmware",
        "  Checksum algorithm: SHA256",
        f"  Checksum : {sha256}",
    ])


def write_all(paths: Sequence[Path], contents: Sequence[bytes]) -> None:
    """Ghi nhiều file gần như nguyên tử: ghi file tạm rồi os.replace; lỗi giữa chừng thì khôi phục bản cũ."""
    originals = [p.read_bytes() for p in paths]
    done: list[int] = []
    try:
        for i, (path, data) in enumerate(zip(paths, contents)):
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_bytes(data)
            try:
                os.replace(tmp, path)
            finally:
                if tmp.exists():
                    tmp.unlink()
            done.append(i)
    except OSError:
        for i in done:
            paths[i].write_bytes(originals[i])
        raise


# ---------------------------------------------------------------- chạy -------
def _default_pio() -> str:
    found = shutil.which("pio")
    if found:
        return found
    local = Path.home() / ".platformio" / "penv" / "Scripts" / "pio.exe"
    return str(local) if local.exists() else "pio"


def _run(cmd: Sequence[str], cwd: Path) -> int:
    return subprocess.run(list(cmd), cwd=cwd, check=False).returncode


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Doi FW_VERSION o 2 ini, build Node M, in checksum goi OTA")
    ap.add_argument("version", help="version moi, dang X.Y.Z (vd 2.0.1)")
    ap.add_argument("--dry-run", action="store_true", help="chi in se lam gi, khong ghi file, khong build")
    ap.add_argument("--no-build", action="store_true", help="chi doi version trong 2 ini")
    ap.add_argument("--upload-port", help="build xong nap luon bang cap (vd COM9)")
    ap.add_argument("--force", action="store_true", help="2 ini dang lech FW_VERSION: van dat ca 2 ve version moi")
    return ap.parse_args(argv)


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT, inis: Sequence[Path] = INIS,
         runner: Runner = _run, pio: str | None = None) -> int:
    args = _parse(argv)
    if not VERSION_RE.fullmatch(args.version):
        print(f"LOI: version '{args.version}' phai co dang X.Y.Z, vd 2.0.1")
        return 2
    raw = [p.read_bytes().decode("utf-8") for p in inis]
    try:
        olds = [read_version(t) for t in raw]
        title = read_title(raw[0])
    except ValueError as e:
        print(f"LOI doc ini: {e}")
        return 2
    if len(set(olds)) != 1:
        print("2 ini dang khac FW_VERSION: " + ", ".join(f"{p} = {v}" for p, v in zip(inis, olds)))
        if not args.force:
            print("LOI: them --force de dat ca 2 ve cung version")
            return 2
    old = olds[0]
    print(f"FW_VERSION: {old} -> {args.version}  (title {title})")
    if old == args.version:
        print("CANH BAO: version TRUNG voi ini hien tai. Node M dang chay dung version nay se KHONG tai goi OTA.")
    cmd = [pio or _default_pio(), "run", "-e", ENV]
    if args.upload_port:
        cmd += ["-t", "upload", "--upload-port", args.upload_port]
    if args.dry_run:
        print("dry-run: se sua " + ", ".join(str(p) for p in inis))
        if not args.no_build:
            print("dry-run: se chay " + " ".join(cmd))
        return 0

    try:
        # bytes: giữ nguyên CRLF/LF của file
        write_all(inis, [set_version(t, args.version).encode("utf-8") for t in raw])
    except OSError as e:
        print(f"LOI ghi ini (da tra ve noi dung cu): {e}")
        return 1
    print("Da doi FW_VERSION o: " + ", ".join(str(p) for p in inis))
    if args.no_build:
        return 0

    print("Build: " + " ".join(cmd))
    if runner(cmd, root) != 0:
        what = "build/upload" if args.upload_port else "build"
        print(f"LOI: {what} that bai. 2 ini dang o {args.version}; sua loi roi chay lai.")
        return 1
    built = root / ".pio" / "build" / ENV / "firmware.bin"
    if not built.is_file():
        print(f"LOI: khong thay {built}")
        return 1
    pkg = root / ".pio" / "ota" / package_name(title, args.version)
    pkg.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(built, pkg)
    sha = _load_checksum_module().sha256_file(pkg)
    print(format_summary(title, args.version, pkg, pkg.stat().st_size, sha))
    if args.upload_port:
        print(f"Da nap {args.version} vao {args.upload_port} bang cap.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
