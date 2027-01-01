"""Run from the repository root with Python 3.12 and local Docker.

    python tests/caddy/run.py

Validate the real Caddyfile and test both hosts over HTTP in isolated containers.
Only the listener and upstream are redirected. The negative control removes URI
redaction in memory. Docker removes each container and its anonymous volumes on
exit. No host mounts or published ports. TLS and production are outside this
check. For a forced interruption use docker rm -fv with the printed name.
"""
import json
import re
import subprocess
from pathlib import Path
from uuid import uuid4


HOSTS = ("marketmetrics.dev", "www.marketmetrics.dev")
CASES = (
    ("GET", "/reset-password/MM17_RESET", 200),
    ("GET", "/verify-email/MM17_VERIFY", 500),
    ("POST", "/auth/google/callback?code=MM17_CODE&state=MM17_STATE", 307),
    ("GET", "/MM17_FAILURE", 502),
)

FIXTURE = r"""
set -eu
cat >/tmp/upstream <<'UPSTREAM'
#!/bin/sh
while IFS= read -r line; do
    printf '%s\n' "$line" >>/tmp/received
    [ "$line" = "$(printf '\r')" ] && break
done
if grep -q '^POST ' /tmp/received; then
    dd bs=1 count=4 2>/dev/null >>/tmp/received
fi
printf 'HTTP/1.1 %s Fixture\r\nLocation: /login?token=MM17_REDIRECT\r\nSet-Cookie: session=MM17_RESPONSE\r\nX-Test: MM17_REPLY\r\nContent-Length: 2\r\nConnection: close\r\n\r\nOK' "$status"
UPSTREAM
chmod +x /tmp/upstream
caddy run --config /tmp/local --adapter caddyfile >/tmp/access 2>/tmp/runtime &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
for n in $(seq 1 50); do
    if nc -z 127.0.0.1 8080; then break; fi
    sleep .1
done
kill -0 "$pid"
request() {
    method=$1 host=$2 path=$3 status=$4
    body=
    if [ "$method" = POST ]; then body=test; fi
    export status
    if [ "$status" != 502 ]; then
        : >/tmp/received
        nc -l -p 8000 -e /tmp/upstream &
        upstream=$!
        sleep .1
    fi
    {
        printf '%s %s HTTP/1.1\r\nHost: %s\r\nAuthorization: Bearer MM17_AUTH\r\nCookie: session=MM17_COOKIE\r\nReferer: https://example.test/MM17_REF\r\nX-Test: MM17_HEADER\r\nContent-Length: %s\r\nConnection: close\r\n\r\n%s' "$method" "$path" "$host" "${#body}" "$body"
        # BusyBox nc closes its socket on stdin EOF.
        sleep .2
    } | nc -w 3 127.0.0.1 8080 >/tmp/response
    grep -q "^HTTP/1.1 $status " /tmp/response
    if [ "$status" != 502 ]; then
        wait "$upstream"
        grep -Fq "$method $path HTTP/1.1" /tmp/received
        if [ "$method" = POST ]; then grep -Fxq "$body" /tmp/received; fi
        for marker in AUTH COOKIE REF HEADER; do grep -Fq "MM17_$marker" /tmp/received; done
        for marker in REDIRECT RESPONSE REPLY; do grep -Fq "MM17_$marker" /tmp/response; done
        grep -iq 'X-Frame-Options: DENY' /tmp/response
    fi
}
"""


def exercise(config, image):
    name = "mm17-" + uuid4().hex
    print("Disposable Caddy container", name, flush=True)
    script = "cat >/tmp/local <<'CONFIG'\n" + config + "\nCONFIG\n" + FIXTURE
    for host in HOSTS:
        for method, path, status in CASES:
            script += f"request {method} {host} '{path}' {status}\n"
    script += 'kill "$pid"\nwait "$pid"\ntrap - EXIT\ncat /tmp/access\ncat /tmp/runtime >&2\n'
    try:
        result = subprocess.run(
            ["docker", "run", "--rm", "--network", "none", "-i", "--name", name,
             "--entrypoint", "sh", image, "-s"],
            input=script, text=True, capture_output=True, timeout=45,
        )
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-fv", name], check=False)
        raise
    if result.returncode:
        raise RuntimeError(f"Fixture failed with exit code {result.returncode}: {result.stderr}")
    return result.stdout, result.stderr


def verify(access, runtime):
    if "MM17_" in access or "MM17_" in runtime:
        raise AssertionError("Synthetic marker leaked")
    if not runtime or "http.log.error" in runtime:
        raise AssertionError("Missing runtime output or unexpected raw proxy errors")
    records = [json.loads(line[line.index("{"):]) for line in access.splitlines() if "http.log.access" in line]
    if len(records) != len(HOSTS) * len(CASES):
        raise AssertionError("Unexpected access record count")
    for record, (method, _, status) in zip(records, CASES * len(HOSTS)):
        if record["request"] != {"method": method, "proto": "HTTP/1.1"} or record["status"] != status:
            raise AssertionError("Unexpected request fields or status")
        if "resp_headers" in record or "user_id" in record:
            raise AssertionError("Unexpected sensitive fields")
        if record["duration"] <= 0 or record["bytes_read"] != (4 if method == "POST" else 0):
            raise AssertionError("Incorrect duration or request byte count")
        if record["size"] != (0 if status == 502 else 2):
            raise AssertionError("Incorrect response byte count")


def main():
    image = re.search(r"(?m)^  caddy:\n    image: (\S+)", Path("docker-compose.yml").read_text())[1]
    config = Path("Caddyfile").read_text()
    subprocess.run(["docker", "run", "--rm", "--network", "none", "-i", image, "caddy",
                    "validate", "--config", "-", "--adapter", "caddyfile"], input=config, text=True, check=True)
    local = config.replace(", ".join(HOSTS), ", ".join(f"http://{host}:8080" for host in HOSTS))
    local = local.replace("app:8000", "127.0.0.1:8000")
    broken = local.replace("request>uri delete", "")
    if broken == local:
        raise AssertionError("Cannot construct URI negative control")
    try:
        verify(*exercise(broken, image))
    except AssertionError as error:
        if str(error) != "Synthetic marker leaked":
            raise
        print("Negative control detected a leak")
    else:
        raise AssertionError("Broken URI filter passed")
    verify(*exercise(local, image))
    print("Both hosts passed redaction and diagnostics for 200, 307, 500 and 502")


if __name__ == "__main__":
    main()
