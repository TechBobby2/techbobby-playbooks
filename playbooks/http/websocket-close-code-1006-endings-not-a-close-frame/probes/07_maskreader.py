"""Why aiohttp accepts a masked server frame: both readers, and the lines that decide it.

The write-up claimed the ending and named the library; this run is where the reason comes from.
It answers three questions and records each answer next to the command that produced it:

    which reader aiohttp actually imports, with and without its C extension
    what each of the two readers does with the masked frame the origin sends
    where in the Python reader the MASK bit stops being a rule and becomes data
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys

import aiohttp

HERE = pathlib.Path(__file__).resolve().parent.parent
CHILD = pathlib.Path(__file__).resolve().parent / "_mask_child.py"
SITE = pathlib.Path(aiohttp.__file__).resolve().parent.parent
READER = SITE / "aiohttp" / "_websocket" / "reader_py.py"
OUT = HERE / "results" / "07_maskreader.json"

#: The three lines that matter, each looked up rather than remembered.
WANTED = {
    "mask_bit": "has_mask = (second_byte >> 7) & 1",
    "mask_state": "self._state = READ_PAYLOAD_MASK if self._has_mask else READ_PAYLOAD",
    "mask_key": "self._frame_mask = data_cstr[start_pos : start_pos + 4]",
    "unmask": "websocket_mask(self._frame_mask, payload_bytearray)",
}


def run(env_extra: dict) -> dict:
    env = dict(os.environ)
    env.pop("AIOHTTP_NO_EXTENSIONS", None)
    env.update(env_extra)
    done = subprocess.run([sys.executable, str(CHILD)], capture_output=True, text=True, env=env,
                          timeout=120)
    if done.returncode != 0:
        raise SystemExit(f"the child ended {done.returncode}: {done.stderr[-400:]}")
    return json.loads(done.stdout.strip().splitlines()[-1])


def lines_of(path: pathlib.Path) -> list[str]:
    return path.read_text(encoding="utf-8").split("\n")


def main() -> None:
    default = run({})
    python_reader = run({"AIOHTTP_NO_EXTENSIONS": "1"})

    text = lines_of(READER)
    located: dict[str, list[int]] = {}
    for key, needle in WANTED.items():
        hits = [number for number, line in enumerate(text, start=1) if needle in line]
        if not hits:
            raise SystemExit(f"{key}: no line contains {needle!r}")
        located[key] = hits
    body = "\n".join(text)
    init = re.search(r"class WebSocketReader:.*?def __init__\((.*?)\) -> None:", body, re.S)
    if not init:
        raise SystemExit("the reader's constructor was not found")
    parameters = [part.strip().split(":")[0] for part in init.group(1).split(",") if part.strip()]
    sides = {word: len(re.findall(word, body, re.I)) for word in ("server", "client", "side")}

    record = {
        "aiohttp": default["aiohttp"],
        "readers": {"default": default, "python_reader": python_reader},
        "both_accept": default["code"] == python_reader["code"],
        "code_reported": default["code"],
        "messages_delivered": {"default": default["messages"],
                               "python_reader": python_reader["messages"]},
        "reader_py": {"file": str(READER.relative_to(SITE)), **located,
                      "init_parameters": parameters, "side_words": sides},
        "websockets_check": "websockets/frames.py:303 compares the MASK bit with the value its "
                            "caller expects for its side and raises ProtocolError",
    }
    with open(OUT, "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=1, sort_keys=True)
        handle.write("\n")
    print(json.dumps(record, indent=1, sort_keys=True))
    if not record["both_accept"]:
        raise SystemExit("the two readers did not agree, so the record cannot say they do")
    print(f"reader lines: {located}, side words: {sides}")


if __name__ == "__main__":
    main()
