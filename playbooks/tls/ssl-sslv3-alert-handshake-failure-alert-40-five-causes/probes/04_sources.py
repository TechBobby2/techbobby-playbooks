"""Every sentence the page quotes, checked against the document it came from.

Sources: RFC 8446 (TLS 1.3), RFC 5246 (TLS 1.2), the Python ssl documentation, the
OpenSSL SSL_CTX_set_cipher_list manual page, and the nginx ngx_http_ssl_module page.
Each file is kept under sources/; the comparison normalises whitespace and the RFC
page furniture before searching for the sentence.

    python3 probes/04_sources.py       # writes results/04_sources.json
"""
from __future__ import annotations

import html
import pathlib
import re
import sys
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import tlsharness as h  # noqa: E402

SOURCES = ROOT / "sources"
OUT = h.RESULTS / "04_sources.json"

FILES = {
    "rfc8446": ("https://www.rfc-editor.org/rfc/rfc8446.txt", "rfc8446.txt", "rfc"),
    "rfc5246": ("https://www.rfc-editor.org/rfc/rfc5246.txt", "rfc5246.txt", "rfc"),
    "py_ssl": ("https://docs.python.org/3/library/ssl.html", "python_ssl.html", "html"),
    "openssl": ("https://docs.openssl.org/3.0/man3/SSL_CTX_set_cipher_list/",
                "openssl_cipher_list.html", "html"),
    "nginx": ("https://nginx.org/en/docs/http/ngx_http_ssl_module.html", "nginx_ssl.html",
              "html"),
}

QUOTES = {
    "hs8446": ("rfc8446",
               'handshake_failure:  Receipt of a "handshake_failure" alert message indicates '
               'that the sender was unable to negotiate an acceptable set of security '
               'parameters given the options available.'),
    "hs5246": ("rfc5246",
               "Reception of a handshake_failure alert message indicates that the sender was "
               "unable to negotiate an acceptable set of security parameters given the "
               "options available.  This is a fatal error."),
    "unknown_ca": ("rfc8446",
                   "unknown_ca:  A valid certificate chain or partial chain was received, but "
                   "the certificate was not accepted because the CA certificate could not be "
                   "located or could not be matched with a known trust anchor."),
    "protocol_version": ("rfc8446",
                         "protocol_version:  The protocol version the peer has attempted to "
                         "negotiate is recognized but not supported (see Appendix D)."),
    "certificate_required": ("rfc8446",
                             "certificate_required:  Sent by servers when a client certificate "
                             "is desired but none was provided by the client."),
    "unrecognized_name": ("rfc8446",
                          "unrecognized_name:  Sent by servers when no server exists identified "
                          'by the name provided by the client via the "server_name" extension '
                          "(see [RFC6066])."),
    "no_application_protocol": ("rfc8446",
                                'no_application_protocol:  Sent by servers when a client '
                                '"application_layer_protocol_negotiation" extension advertises '
                                "only protocols that the server does not support (see "
                                "[RFC7301])."),
    "after_finished": ("rfc8446",
                       "Any records following a Finished message MUST be encrypted under the "
                       "appropriate application traffic key as described in Section 7.2.  In "
                       "particular, this includes any alerts sent by the server in response to "
                       "client Certificate and CertificateVerify messages."),
    "alert_fragments": ("rfc8446",
                        "Alert messages (Section 6) MUST NOT be fragmented across records, and "
                        "multiple alert messages MUST NOT be coalesced into a single "
                        "TLSPlaintext record."),
    "logging_alerts": ("rfc8446",
                       "The implementation SHOULD provide a way to facilitate logging the "
                       "sending and receiving of alerts."),
    "insufficient_security": ("rfc8446",
                              'insufficient_security:  Returned instead of "handshake_failure" '
                              "when a negotiation has failed specifically because the server "
                              "requires parameters more secure than those supported by the "
                              "client."),
    "py_reason": ("py_ssl",
                  "A string mnemonic designating the reason this error occurred, for example "
                  "CERTIFICATE_VERIFY_FAILED."),
    "ossl_ciphersuites": ("openssl",
                          "This function does not impact TLSv1.3 ciphersuites. Use "
                          "SSL_CTX_set_ciphersuites() to configure those."),
    "nginx_reject": ("nginx",
                     "If enabled, SSL handshakes in the server block will be rejected."),
    "nginx_verify_client": ("nginx",
                            "Enables verification of client certificates."),
}


def tidy(text: str) -> str:
    text = text.replace("`", "").replace("\u00a0", " ")
    text = re.sub(r"\s+([,.:;])", r"\1", text)
    text = text.replace("( ", "(").replace(" )", ")")
    return " ".join(text.split())


def normalise_rfc(text: str) -> str:
    text = re.sub(r"\n\f?RFC \d+[^\n]*\n", "\n", text)
    text = re.sub(r"\n[^\n]*\[Page \d+\]\n", "\n", text)
    text = text.replace("\f", "\n")
    return tidy(text)


def normalise_html(text: str) -> str:
    return tidy(re.sub(r"<[^>]+>", " ", html.unescape(html.unescape(text))))


def fetch(name: str) -> str:
    url, filename, kind = FILES[name]
    path = SOURCES / filename
    if not path.exists():
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (research)"})
        with urllib.request.urlopen(request, timeout=60) as response:
            path.write_bytes(response.read())
    body = path.read_text(encoding="utf-8", errors="replace")
    if kind == "rfc":
        return normalise_rfc(body)
    return normalise_html(body)


def main() -> None:
    bodies = {name: fetch(name) for name in FILES}
    quotes = {}
    missing = []
    for key, (source, quote) in QUOTES.items():
        needle = tidy(quote)
        found = needle in bodies[source]
        if not found:
            missing.append(key)
        quotes[key] = {"source": source, "url": FILES[source][0], "file": FILES[source][1],
                       "quote": quote, "found": found}
    record = {
        "sources": {name: {"url": FILES[name][0], "file": FILES[name][1],
                           "bytes": (SOURCES / FILES[name][1]).stat().st_size}
                    for name in FILES},
        "quotes": quotes,
        "quote_count": len(quotes),
        "found_count": len(quotes) - len(missing),
        "missing": missing,
    }
    h.write_result("04_sources.json", record)
    print(f"{record['found_count']} of {record['quote_count']} quotations found verbatim")
    if missing:
        for key in missing:
            print("  missing:", key, repr(quotes[key]["quote"][:90]))
        raise SystemExit(f"not found: {missing}")


if __name__ == "__main__":
    main()
