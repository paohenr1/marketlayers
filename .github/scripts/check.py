import json
import os
import random
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def denied(*args, **kwargs):
    raise RuntimeError("Test suite: real network disabled")


def run_tests(seed, directory):
    import pytest

    socket.create_connection = denied
    socket.socket.connect = denied
    socket.socket.connect_ex = denied
    socket.getaddrinfo = denied
    order = []
    outcomes = {}

    class Record:
        def pytest_collection_modifyitems(self, items):
            random.Random(seed).shuffle(items)
            order.extend(item.nodeid for item in items)

        def pytest_runtest_logreport(self, report):
            outcomes.setdefault(report.nodeid, {})[report.when] = report.outcome

    start = time.perf_counter()
    code = pytest.main(
        [
            "-q",
            "-rs",
            "--tb=short",
            "-p",
            "no:cacheprovider",
            "--basetemp",
            str(directory / "pytest"),
        ],
        plugins=[Record()],
    )
    result = {
        "seed": seed,
        "elapsed_seconds": time.perf_counter() - start,
        "exit": int(code),
        "order": order,
        "outcomes": outcomes,
    }
    (directory / "result.json").write_text(json.dumps(result), encoding="utf-8")
    print(json.dumps(result), flush=True)
    return int(code)


def main():
    env = {
        name: value
        for name, value in os.environ.items()
        if not re.search(
            r"SEC_CONTACT_EMAIL|API_KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|AUTHORIZATION|^AWS_|^AZURE_",
            name,
            re.IGNORECASE,
        )
    }
    env.update(
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        PYTHONDONTWRITEBYTECODE="1",
        HTTP_PROXY="http://127.0.0.1:1",
        HTTPS_PROXY="http://127.0.0.1:1",
        ALL_PROXY="http://127.0.0.1:1",
        NO_PROXY="",
    )
    results = []
    with tempfile.TemporaryDirectory(prefix="ml-check-") as tmp:
        for seed in (1727, 8137):
            directory = Path(tmp) / str(seed)
            directory.mkdir()
            env["PYTHONHASHSEED"] = str(seed)
            child = subprocess.run(
                [sys.executable, "-B", __file__, str(seed), str(directory)],
                env=env,
                check=False,
            )
            result = directory / "result.json"
            if not result.is_file():
                raise SystemExit("Test process did not produce a result")
            results.append(json.loads(result.read_text(encoding="utf-8")))
            if child.returncode != results[-1]["exit"]:
                raise SystemExit("Test result disagrees with process exit status")
    first, second = results
    if (
        first["exit"]
        or second["exit"]
        or not first["order"]
        or first["order"] == second["order"]
        or sorted(first["order"]) != sorted(second["order"])
        or first["outcomes"] != second["outcomes"]
    ):
        raise SystemExit("Test failure or inconsistent repeated test results")
    print("Repeated suite: identical cases and outcomes in different orders")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        raise SystemExit(run_tests(int(sys.argv[1]), Path(sys.argv[2])))
    raise SystemExit(main())
