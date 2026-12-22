"""Hold one accepted loopback socket without reading or closing it, for the child_exit cell.

    python3 probes/holder.py     # prints the listening port on the first line, then waits
"""
from __future__ import annotations

import socket
import time

listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
listener.bind(("127.0.0.1", 0))
listener.listen(1)
print(listener.getsockname()[1], flush=True)
conn, _ = listener.accept()
time.sleep(60)
