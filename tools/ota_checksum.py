"""ota_checksum.py — In kích thước và SHA-256 của file firmware .bin."""
import hashlib
import sys
from pathlib import Path


def sha256_file(path: Path, block: int = 65536) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(block), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    if len(sys.argv) != 2:
        raise SystemExit("cach dung: python ota_checksum.py <firmware.bin>")
    p = Path(sys.argv[1])
    size = p.stat().st_size
    print(f"file     : {p}")
    print(f"size     : {size} byte ({size / 1024:.1f} KB)")
    print(f"chunks   : {-(-size // 4096)} (chunk 4096 byte)")
    print(f"SHA256   : {sha256_file(p)}")


if __name__ == "__main__":
    main()
