"""Run this file in PyCharm to start the document QA workspace."""
import argparse
import os
import socket
from pathlib import Path


def available_port(preferred, attempts=20):
    for port in range(preferred, min(preferred + attempts, 65536)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            if os.name == "nt":
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError(f"No available local port starting at {preferred}.")


def main():
    parser = argparse.ArgumentParser(description="Start the Zhiye document workspace")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    port = available_port(args.port)
    if port != args.port:
        print(f"Port {args.port} is busy; using {port} instead.", flush=True)
    os.chdir(Path(__file__).resolve().parent)
    import uvicorn
    print(f"\nOpen your browser: http://127.0.0.1:{port}\n", flush=True)
    uvicorn.run("app.main:app", host="127.0.0.1", port=port, reload=args.reload)


if __name__ == "__main__":
    main()
