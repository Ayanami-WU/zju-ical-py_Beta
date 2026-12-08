"""Optional Linux bootstrap for root-owned injected files; service runs as 10001."""

import ctypes
import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path

PRIVATE_INPUTS = (
    "ZJUICAL_KEY_FILE", "DATABASE_URL_FILE", "PGPASSFILE", "PGSSLKEY",
    "ZJUICAL_TLS_KEY_FILE", "OTEL_EXPORTER_OTLP_CLIENT_KEY",
)
UID = GID = 10001


def private_bytes(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise ValueError("Injected secret must be a regular file")
        value = source.read(65537)
    if not value or len(value) > 65536:
        raise ValueError("Injected secret size invalid")
    return value


def memory_directory(path):
    path = Path(path).resolve(strict=True)
    matches = []
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        before, after = line.split(" - ", 1)
        mount = Path(before.split()[4].replace("\\040", " "))
        if path == mount or mount in path.parents:
            matches.append((len(mount.parts), after.split()[0]))
    if not matches or max(matches)[1] != "tmpfs":
        raise ValueError("Runtime secrets directory must be tmpfs")
    return path


def prepare():
    if os.geteuid() != 0:
        if os.geteuid() != UID or os.getegid() != GID:
            raise ValueError("Service identity must be 10001:10001")
        return None
    if sys.platform != "linux" or os.environ.get("ZJUICAL_BOOTSTRAP_SECRETS") != "true":
        raise ValueError("Root bootstrap requires explicit Linux opt-in")
    os.umask(0o077)
    # Read bounded regular files once; never change platform-owned inputs.
    values = {path: private_bytes(path) for name in PRIVATE_INPUTS if (path := os.environ.get(name))}
    parent = memory_directory(os.environ.get("ZJUICAL_RUNTIME_SECRETS_DIR", "/dev/shm"))
    folder = Path(tempfile.mkdtemp(prefix="zjuical-private-", dir=parent))
    try:
        os.chown(folder, UID, GID)
        os.setgroups([])
        os.setgid(GID)
        os.setuid(UID)
        # Prevent privilege recovery via setuid executables after dropping root.
        if ctypes.CDLL(None, use_errno=True).prctl(38, 1, 0, 0, 0) != 0:
            raise OSError("Cannot set no_new_privs")
        staged = {}
        for index, (source, value) in enumerate(values.items()):
            path = folder / str(index)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as target:
                target.write(value)
            staged[source] = str(path)
        for name in PRIVATE_INPUTS:
            if os.environ.get(name) in staged:
                os.environ[name] = staged[os.environ[name]]
        return folder
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def main():
    if sys.argv[1:] not in (["web"], ["worker"]):
        raise ValueError("Expected web or worker")
    prepare()
    module = "server" if sys.argv[1] == "web" else "server.worker"
    os.execv(sys.executable, [sys.executable, "-m", module])


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        raise SystemExit(f"Bootstrap failed: {type(error).__name__}") from None
