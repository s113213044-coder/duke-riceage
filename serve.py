import json
import socket
import sys
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

from app import BUILD_ID, create_app


def running_build(port):
    try:
        with build_opener(ProxyHandler({})).open(
            f"http://127.0.0.1:{port}/api/health", timeout=0.5
        ) as response:
            return json.load(response).get("build", "")
    except (HTTPError, ValueError, AttributeError):
        return ""
    except OSError:
        return None


def main():
    for port in range(5088, 5098):
        build = running_build(port)
        if build == BUILD_ID:
            print(f"Fridge {BUILD_ID} is already running at http://127.0.0.1:{port}/", flush=True)
            return 2
        if build is not None:
            print(f"Port {port} is in use by another server; trying the next port.", flush=True)
            continue
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("0.0.0.0", port))
            except OSError:
                print(f"Port {port} is in use by another server; trying the next port.", flush=True)
                continue
        print(f"Fridge {BUILD_ID}: http://127.0.0.1:{port}/", flush=True)
        create_app().run(host="0.0.0.0", port=port, use_reloader=False)
        return 0
    print("No available port between 5088 and 5097.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
