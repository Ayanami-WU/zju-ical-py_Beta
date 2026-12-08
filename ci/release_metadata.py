"""Record the actual GitHub Actions image digest; never accepts a mutable tag."""

import json
import os
import re
from pathlib import Path


def metadata(environment):
    repository = environment["GITHUB_REPOSITORY"]
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("Invalid source repository")
    image = environment["PUBLISHED_IMAGE"]
    expected = "ghcr.io/" + repository.split("/")[0].lower() + "/zjuical"
    if not re.fullmatch(re.escape(expected) + r"@sha256:[a-f0-9]{64}", image):
        raise ValueError("Expected an immutable image from the workflow owner's GHCR repository")
    commit = environment["GITHUB_SHA"]
    if not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise ValueError("Invalid source commit")
    ref = environment["GITHUB_REF"]
    if not ref.startswith("refs/heads/") or not re.fullmatch(r"refs/heads/[A-Za-z0-9_./-]+", ref):
        raise ValueError("Only branch builds are published")
    ids = [environment[key] for key in ["GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT"]]
    if any(not re.fullmatch(r"[1-9][0-9]*", value) for value in ids):
        raise ValueError("Invalid workflow run identity")
    return {
        "version": 1, "image": image, "platforms": ["linux/amd64"],
        "source": {
            "provider": "github-actions", "repository": repository, "commit": commit, "ref": ref,
            "workflow": ".github/workflows/publish-container.yml",
            "run_id": int(ids[0]), "run_attempt": int(ids[1]),
        },
    }


def main():
    value = metadata(os.environ)
    Path("published-image.json").write_text(json.dumps(value, indent=2) + "\n")
    Path("published-image.env").write_text("PUBLISHED_IMAGE=" + value["image"] + "\n")


if __name__ == "__main__":
    main()
