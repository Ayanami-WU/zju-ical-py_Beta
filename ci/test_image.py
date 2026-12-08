"""Exercise the built image against a disposable PostgreSQL network namespace."""

import argparse
import json
import subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--postgres-container", required=True)
    parser.add_argument("--tls-fixture", required=True, type=Path)
    args = parser.parse_args()
    container = json.loads(subprocess.check_output(["docker", "inspect", args.postgres_container], text=True))[0]
    if not container["Name"].startswith("/zjuical-pg-qa-") or "POSTGRES_DB=zjuical_qa" not in container["Config"]["Env"]:
        raise ValueError("Only an explicitly named disposable QA database is allowed")
    root = Path(__file__).resolve().parents[1]
    command = [
        "docker", "run", "--rm", "-i", "--platform", "linux/amd64", "--network", "container:" + args.postgres_container,
        "--read-only", "--user", "0:0", "--tmpfs", "/tmp:size=64m,mode=1777",
        "--memory", "512m", "--cpus", "2", "--pids-limit", "128", "--log-driver", "none",
    ]
    for path in ["tests", "tools", "ci", "webical.py", "zjuical.py"]:
        command.extend(["--mount", f"type=bind,src={root / path},dst=/app/{path},readonly"])
    command.extend([
        "--mount", f"type=bind,src={args.tls_fixture.resolve()},dst=/qa-input,readonly",
        "-e", "ZJUICAL_TEST_DATABASE_URL=postgresql://postgres:disposable-ci-only@127.0.0.1:5432/zjuical_qa",
        "-e", "ZJUICAL_TEST_ALLOW_RESET=yes", "-e", "ZJUICAL_TEST_DATABASE_TLS_DIR=/tmp/qa-tls",
        "--entrypoint", "python", args.image, "-",
    ])
    # The image's default user remains 10001. Tests use root solely to exercise
    # the bootstrap's real privilege drop and copy synthetic keys with valid ownership.
    script = """
import os,shutil,sys
from pathlib import Path
root=Path('/tmp/qa-tls');root.mkdir(mode=0o700)
for source in Path('/qa-input').iterdir():
 if source.is_file():
  target=root/source.name;shutil.copyfile(source,target);target.chmod(0o600)
os.execv(sys.executable,[sys.executable,'-m','unittest','discover','-s','tests','-q'])
"""
    subprocess.run(command, input=script, text=True, check=True)


if __name__ == "__main__":
    main()
