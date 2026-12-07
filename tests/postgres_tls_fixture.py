"""Configure TLS only on a disposable, explicitly named zjuical_qa container."""

import argparse
import json
import subprocess
from pathlib import Path

from tests.test_runtime import certificates


def prepare(container, folder):
    if not container.startswith("zjuical-pg-qa-"):
        raise ValueError("Only disposable zjuical-pg-qa-* containers are allowed")
    metadata = json.loads(subprocess.check_output(["docker", "inspect", container], text=True))[0]
    if "POSTGRES_DB=zjuical_qa" not in metadata["Config"]["Env"]:
        raise ValueError("Test database identity mismatch")
    folder.mkdir(mode=0o700, exist_ok=False)
    certificates(folder)
    destination = "/tmp/zjuical-qa-tls"
    subprocess.run(["docker", "exec", container, "mkdir", destination], check=True)
    for name in ["server.pem", "server.key", "ca.pem"]:
        subprocess.run(["docker", "cp", str(folder / name), container + ":" + destination + "/" + name], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["docker", "exec", container, "chown", "-R", "postgres:postgres", destination], check=True)
    statements = f"""ALTER SYSTEM SET ssl='on';
ALTER SYSTEM SET ssl_cert_file='{destination}/server.pem';
ALTER SYSTEM SET ssl_key_file='{destination}/server.key';
ALTER SYSTEM SET ssl_ca_file='{destination}/ca.pem';
"""
    subprocess.run(["docker", "exec", "-i", container, "psql", "-v", "ON_ERROR_STOP=1", "-U", "postgres"],
                   input=statements, text=True, check=True, stdout=subprocess.DEVNULL)
    # SSL connections require certificate authentication. Plaintext remains QA-only.
    script = """hba="$PGDATA/pg_hba.conf"
{ printf '%s\\n' 'hostssl all all 0.0.0.0/0 cert' 'hostssl all all ::/0 cert'; cat "$hba"; } > /tmp/zjuical-qa-hba
cat /tmp/zjuical-qa-hba > "$hba"
"""
    subprocess.run(["docker", "exec", container, "sh", "-eu", "-c", script], check=True)
    subprocess.run(["docker", "exec", container, "psql", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-c", "SELECT pg_reload_conf()"], check=True, stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    prepare(args.container, args.output)
    print("Disposable PostgreSQL TLS fixture configured")
