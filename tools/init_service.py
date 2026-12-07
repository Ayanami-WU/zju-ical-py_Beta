"""Initialize a NEW local development installation; never replace existing secrets."""

import argparse
import base64
import os
import secrets
from pathlib import Path


def initialize(root):
    folder, env = root / ".secrets", root / ".env"
    if env.exists() or folder.exists() and any(folder.iterdir()):
        raise ValueError("已有配置或密钥；拒绝初始化，请保留原主密钥并按迁移文档处理")
    folder.mkdir(mode=0o700, exist_ok=True)
    folder.chmod(0o700)
    password = secrets.token_urlsafe(32)
    values = {
        "zjuical.key": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
        "postgres-password": password,
        "database-url": "postgresql://zjuical:" + password + "@postgres:5432/zjuical_dev",
    }
    for name, value in values.items():
        # Bind-backed Compose secrets must be readable by the non-root container.
        # The enclosing host directory is private. These are local dev secrets only.
        path = folder / name
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(fd, "w") as file:
            file.write(value + "\n")
        path.chmod(0o644)
    fd = os.open(env, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as file:
        file.write((root / ".env.example").read_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--new-install", required=True, action="store_true")
    parser.parse_args()
    try:
        initialize(Path(__file__).resolve().parents[1])
    except ValueError as error:
        raise SystemExit(str(error)) from None
    print("已创建本机开发配置及密钥；单独备份 .secrets，不要提交到 Git。")


if __name__ == "__main__":
    main()
