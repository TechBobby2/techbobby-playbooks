"""The source lines quoted in the article, each with its file and line, read from the installed
packages and from the two RFC texts."""
from __future__ import annotations

import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
ROOT = pathlib.Path("/workspace/.local/lib/python3.12/site-packages")
STDLIB = pathlib.Path("/usr/local/lib/python3.12")
RESULTS = HERE.parent / "results"
OUT = RESULTS / "05_sources.json"

WANTED = [
    # key, file, one line that must be in it, and how many lines around it to print
    ("http_read_amt", STDLIB / "http/client.py",
     "Ideally, we would raise IncompleteRead if the content-length", 2, 3),
    # The comment itself, without the code around it and without the leading '# ' of each line,
    # so the quotation is the sentence CPython wrote.
    ("http_read_amt_comment", STDLIB / "http/client.py",
     "Ideally, we would raise IncompleteRead if the content-length", 0, 1),
    ("http_partial", STDLIB / "http/client.py", "self.partial = partial", 1, 3),
    ("http_safe_read", STDLIB / "http/client.py", "raise IncompleteRead(data, amt - len(data))",
     0, 2),
    ("urllib3_broken", ROOT / "urllib3/response.py",
     'raise ProtocolError(f"Connection broken: {e!r}", e) from e', 0, 1),
    ("urllib3_premature", ROOT / "urllib3/response.py",
     'raise ProtocolError("Response ended prematurely") from None', 0, 1),
    # urllib3 2.x checks the declared length itself, which is why a Content-Length cut does not
    # have to wait for http.client to notice it.
    ("urllib3_enforce", ROOT / "urllib3/response.py", "and self.length_remaining != 0", 3, 8),
    ("urllib3_enforce_default", ROOT / "urllib3/response.py",
     "enforce_content_length: bool = True", 0, 0),
    ("requests_chunked", ROOT / "requests/models.py", "raise ChunkedEncodingError(e)", 0, 2),
    ("httpx_remote", ROOT / "httpx/_exceptions.py", "The protocol was violated by the server.", 0,
     3),
    ("h11_cl_eof", ROOT / "h11/_readers.py",
     "peer closed connection without sending complete message body ", 1, 5),
    ("h11_chunk_eof", ROOT / "h11/_readers.py", "(incomplete chunked read)", 2, 0),
    ("h11_chunk_header", ROOT / "h11/_readers.py", "illegal chunk header", 2, 0),
    ("aiohttp_payload", ROOT / "aiohttp/client_exceptions.py",
     'class ClientPayloadError(ClientError):', 0, 2),
    ("aiohttp_length", ROOT / "aiohttp/http_exceptions.py",
     "Not enough data to satisfy content length header.", 0, 1),
    ("aiohttp_bad_frame", ROOT / "aiohttp/http_exceptions.py",
     "class BadHttpMessage(HttpProcessingError):", 0, 2),
    ("http_chunk_funnel", STDLIB / "http/client.py",
     "chunk_left = self._read_next_chunk_size()", 1, 2),
    ("http_chunk_size", STDLIB / "http/client.py", "return int(line, 16)", 1, 2),
]

# RFC quotes: one whole paragraph each, so no sentence is cut and the section is recorded.
RFC_9112 = [
    ("rfc_cl", "6.3, rule 6", "If a valid Content-Length header field is present without"),
    ("rfc_chunked", "7.1", "The chunked transfer coding is complete"),
    ("rfc_chunked_parse", "7.1", "A recipient MUST be able to parse and decode the chunked transfer"),
    ("rfc_record", "8", "A client that receives an incomplete response message"),
    ("rfc_incomplete_body", "8", "A message body that uses the chunked transfer coding is incomplete"),
    ("rfc_retry", "9.3.1", "Connections can be closed at any time"),
]
RFC_9110 = [
    ("rfc_idempotent", "9.2.2", "A request method is considered \"idempotent\""),
    ("rfc_no_retry", "9.2.2", "A client SHOULD NOT automatically retry a request with a non-"),
]


def block(path: pathlib.Path, needle: str, before: int, after: int) -> tuple[int, str]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    for number, line in enumerate(lines, start=1):
        if needle in line:
            start = max(1, number - before)
            end = min(len(lines), number + after)
            return number, "\n".join(lines[start - 1:end])
    raise SystemExit(f"{path}: no line contains {needle!r}")


def paragraph(lines: list[str], needle: str) -> tuple[int, str]:
    """The whole paragraph that contains the needle, with its first line number."""
    for number, line in enumerate(lines, start=1):
        if needle in line:
            start = number
            while start > 1 and lines[start - 2].strip():
                start -= 1
            end = number
            while end < len(lines) and lines[end].strip():
                end += 1
            text = " ".join(" ".join(lines[start - 1:end]).split())
            # The RFC text is hard-wrapped; a hyphen at a line end belongs to the word.
            return start, re.sub(r"(?<=[A-Za-z])- (?=[a-z])", "-", text)
    raise SystemExit(f"no line starts the paragraph {needle!r}")


def main() -> None:
    quotes = {}
    for key, path, needle, before, after in WANTED:
        number, text = block(path, needle, before, after)
        if key == "http_read_amt_comment":
            text = " ".join(line.strip().lstrip("#").strip() for line in text.splitlines())
        quotes[key] = {"file": str(path), "line": number, "quote": text.strip("\n")}
        print(f"{key:24} {path.name}:{number}")
    for document, wanted in (("RFC 9112", RFC_9112), ("RFC 9110", RFC_9110)):
        name = f"rfc{document.split()[1]}.txt"
        lines = (RESULTS / name).read_text(encoding="utf-8-sig").splitlines()
        for key, section, needle in wanted:
            number, text = paragraph(lines, needle)
            quotes[key] = {"file": document, "section": section, "line": number, "quote": text}
            print(f"{key:24} {document} section {section}, line {number}")
    OUT.write_text(json.dumps({"quotes": quotes}, ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8")


if __name__ == "__main__":
    main()
