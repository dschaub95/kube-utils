"""Install a T3 launcher that also works when T3 re-execs itself for peer DNS."""

import errno
from pathlib import Path
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile


def check(binary):
    subprocess.run([binary, "--version"], check=True, stdout=subprocess.DEVNULL, timeout=30)


def prepare(binary):
    try:
        check(binary)
        return binary
    except OSError as error:
        if error.errno != errno.ENOEXEC:
            raise

    compatible = binary.with_name("t3-uek")
    stamp = binary.with_name("t3-uek.source")
    info = binary.stat()
    fingerprint = f"{info.st_ino}:{info.st_size}:{info.st_ctime_ns}"
    try:
        if stamp.read_text() == fingerprint and compatible.stat().st_size == info.st_size:
            check(compatible)
            return compatible
    except (OSError, subprocess.SubprocessError):
        pass  # Missing or unusable cache; rebuild from the release.

    # Oracle UEK rejects the oversized PT_NOTE containing Node's SEA payload.
    # Limit the kernel's file view to the GNU build ID. Node walks
    # the full in-memory note via p_memsz, backed by the unchanged PT_LOAD.
    with binary.open("rb") as source:
        header = source.read(64)
        if header[:6] != b"\x7fELF\x02\x01":
            raise ValueError("Expected a little-endian ELF64 T3 executable")
        offset = struct.unpack_from("<Q", header, 32)[0]
        stride, count = struct.unpack_from("<HH", header, 54)
        for pos in range(offset, offset + stride * count, stride):
            source.seek(pos)
            kind, _, start, _, _, size, memory, _ = struct.unpack("<II6Q", source.read(56))
            if kind != 4 or size <= 4096 or size != memory:  # PT_NOTE
                continue
            source.seek(start)
            build_id = source.read(36)
            if build_id[:16] == struct.pack("<III4s", 4, 20, 3, b"GNU\0"):
                break
        else:
            raise ValueError("Unrecognized T3 ELF layout on this kernel")

    with tempfile.TemporaryDirectory(dir=binary.parent) as tmp:
        candidate = Path(tmp) / compatible.name
        shutil.copyfile(binary, candidate)
        with candidate.open("r+b") as output:
            output.seek(pos + 32)  # Elf64_Phdr.p_filesz
            output.write(struct.pack("<Q", len(build_id)))
        shutil.copymode(binary, candidate)
        check(candidate)
        candidate.replace(compatible)
        marker = Path(tmp) / stamp.name
        marker.write_text(fingerprint)
        marker.replace(stamp)
    return compatible


binary = prepare(Path(sys.argv[1]).absolute() / "t3")
launcher = Path.home() / ".local/bin/t3"
with tempfile.TemporaryDirectory(dir=launcher.parent) as tmp:
    script = Path(tmp) / "t3"
    script.write_text(f'#!/bin/sh\nexec {shlex.quote(str(binary))} "$@"\n')
    script.chmod(0o755)
    script.replace(launcher)
