import os
from pathlib import Path
import shutil
import signal
import sqlite3
import sys
import tempfile
import time
from urllib.parse import quote

os.umask(0o077)
# Exit through the finally blocks on SIGTERM, so a snapshot stopped at shutdown leaves no temporary files.
signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
source, destination = map(Path, sys.argv[1:3])


def is_sqlite(path):
    try:
        with open(path, "rb") as file:
            return file.read(16) == b"SQLite format 3\0"
    except OSError:
        return False


def snapshot():
    databases = []
    for root, directories, files in os.walk(source):
        # Skip runtime folders only at the top: tools keep real state in nested folders with these names.
        if Path(root) == source:
            directories[:] = [name for name in directories if name not in {"logs", "cache", "tmp", ".tmp"}]
        relative = Path(root).relative_to(source)
        target = destination / relative
        # A saved link or file may now be a real folder in the source: replace it, so mkdir doesn't fail or write
        # through the link. Never unlink the destination root itself.
        if relative != Path(".") and (target.is_symlink() or target.is_file()):
            target.unlink()
        target.mkdir(parents=True, exist_ok=True)
        # os.walk lists a symlink to a folder under directories and doesn't descend into it; copy it as a link,
        # like symlinks to files, so links such as ~/.claude/skills/<name> survive a restore.
        links = [name for name in directories if (Path(root) / name).is_symlink()]
        for name in files + links:
            original = Path(root) / name
            copied = target / name
            # T3 holds this empty ownership-lock database exclusively for its lifetime.
            if name == "server-owner.sqlite" or name.endswith(("-wal", "-shm", "-journal")):
                continue
            if is_sqlite(original):
                databases.append((original, copied))
                continue
            # Agents keep creating and deleting files while this runs; skip the ones that vanish.
            temporary = copied.with_name(f"{copied.name}.{os.getpid()}.backup-tmp")
            try:
                # is_file, so a saved folder never passes as unchanged.
                if copied.is_file() and not original.is_symlink():
                    a, b = original.stat(), copied.stat()
                    if a.st_size == b.st_size and a.st_mtime_ns == b.st_mtime_ns:
                        continue
                try:
                    shutil.copy2(original, temporary, follow_symlinks=False)
                    # os.replace can't overwrite a folder, which the source may have turned into a link or file.
                    if copied.is_dir() and not copied.is_symlink():
                        shutil.rmtree(copied)
                    os.replace(temporary, copied)
                finally:
                    temporary.unlink(missing_ok=True)
            except FileNotFoundError:
                pass
    for original, copied in databases:
        with tempfile.NamedTemporaryFile(dir=copied.parent, suffix=".sqlite", delete=False) as file:
            temporary = Path(file.name)
        try:
            reader = sqlite3.connect("file:" + quote(str(original)) + "?mode=ro", uri=True, timeout=5, isolation_level=None)
            writer = sqlite3.connect(temporary)
            try:
                # Hold a read transaction, so a locked database fails within the timeout instead of the backup
                # retrying forever, and writers can't interrupt the copy.
                reader.execute("BEGIN")
                reader.execute("SELECT count(*) FROM sqlite_master").fetchone()
                reader.backup(writer)
            finally:
                writer.close()
                reader.close()
            os.replace(temporary, copied)
        except sqlite3.Error as error:
            # A vanished or exclusively locked database keeps its previous snapshot instead of failing the whole run.
            if original.exists():
                print("skipped", original, type(error).__name__, error, file=sys.stderr, flush=True)
        finally:
            temporary.unlink(missing_ok=True)
    (destination / ".complete").touch()
    print(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "snapshot of", source, "complete", flush=True)


if sys.argv[3] == "once":
    snapshot()
else:
    while True:
        time.sleep(300)
        try:
            snapshot()
        except Exception as error:
            print(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "T3 snapshot failed", type(error).__name__, flush=True)
