"""Require the pushed image to contain exactly the tested filesystem/runtime."""

import argparse
import json
import os
import subprocess


def require_match(tested, published):
    for field in ["Architecture", "Os", "RootFS"]:
        if tested[field] != published[field]:
            raise ValueError("Published image differs from the tested filesystem")
    for field in ["User", "Cmd", "Entrypoint", "Env", "WorkingDir", "Labels", "ExposedPorts"]:
        if tested["Config"].get(field) != published["Config"].get(field):
            raise ValueError("Published image differs from the tested runtime configuration")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tested", default="zjuical-service:ci")
    args = parser.parse_args()
    image = os.environ["PUBLISHED_IMAGE"]
    if not image.startswith("ghcr.io/") or "@sha256:" not in image:
        raise ValueError("Immutable GHCR image required")
    subprocess.run(["docker", "pull", image], check=True)
    images = [json.loads(subprocess.check_output(["docker", "image", "inspect", name], text=True))[0]
              for name in [args.tested, image]]
    require_match(*images)
    print("Published filesystem and runtime match the tested image")


if __name__ == "__main__":
    main()
