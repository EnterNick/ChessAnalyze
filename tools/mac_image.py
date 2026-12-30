"""Make a test drag-and-drop disk image, or use Apple's native image builder on a Mac."""

import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def cross_image(source, work, image):
    """Keep only the HFS+ partition. Verify the UDIF conversion by decoding it independently."""
    iso = work / "hybrid.iso"
    subprocess.run(["xorriso", "-as", "mkisofs", "-R", "-hfsplus", "-V", "ChessAnalyze",
                    "-o", str(iso), str(source)], check=True)
    metadata = subprocess.check_output(["xorriso", "-indev", str(iso), "-report_system_area", "plain"], text=True)
    block = re.search(r"APM block size\s*:\s*(\d+)", metadata)
    volume = re.search(r"APM partition type\s*:\s*(\d+)\s+Apple_HFS\s*\n"
                       r"APM start and size\s*:\s*\1\s+(\d+)\s+(\d+)", metadata)
    if not block or not volume or block[1] != "512":
        raise RuntimeError("Не удалось определить раздел HFS+.")
    raw = work / "volume.hfs"
    length = int(volume[3]) * 512
    with iso.open("rb") as stream, raw.open("xb") as target:
        stream.seek(int(volume[2]) * 512)
        while length:
            chunk = stream.read(min(length, 1024 * 1024))
            if not chunk:
                raise RuntimeError("Неполный раздел HFS+.")
            target.write(chunk)
            length -= len(chunk)
    subprocess.run(["dmg", "dmg", str(raw), str(image)], stdout=subprocess.DEVNULL, check=True)
    restored = work / "roundtrip.hfs"
    subprocess.run(["dmg2img", "-s", str(image), str(restored)], check=True)
    with raw.open("rb") as before, restored.open("rb") as after:
        if hashlib.file_digest(before, "sha256").digest() != hashlib.file_digest(after, "sha256").digest():
            raise RuntimeError("Образ не прошёл обратную проверку.")


def make_dmg(bundle, destination):
    if destination.exists():
        raise FileExistsError(destination)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        work = Path(tmp)
        folder = work / "volume"
        folder.mkdir()
        shutil.copytree(bundle, folder / "ChessAnalyze.app", symlinks=True)
        (folder / "Applications").symlink_to("/Applications", target_is_directory=True)
        image = work / "test.dmg"
        if sys.platform == "darwin":
            subprocess.run(["hdiutil", "create", "-volname", "ChessAnalyze", "-fs", "HFS+",
                            "-srcfolder", str(folder), "-format", "UDZO", str(image)], check=True)
            subprocess.run(["hdiutil", "verify", str(image)], check=True)
        else:
            cross_image(folder, work, image)
        image.rename(destination)
        print("Тестовый образ", destination)
