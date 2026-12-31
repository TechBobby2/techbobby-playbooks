import os
import socket
import ssl
import tempfile
import threading
import time
import select

CERT = """-----BEGIN CERTIFICATE-----
MIIBfDCCASOgAwIBAgIUfSxMMiB4SrjIlIUe0H7fPPyEqV0wCgYIKoZIzj0EAwIw
FDESMBAGA1UEAwwJbG9jYWxob3N0MB4XDTI2MTIzMTEyMTAxMVoXDTI3MDEzMDEy
MTAxMVowFDESMBAGA1UEAwwJbG9jYWxob3N0MFkwEwYHKoZIzj0CAQYIKoZIzj0D
AQcDQgAE1jGFXmAYfDUnUgxjifAwzX0CO+ptYsBugi55JacB+8qwd19ox/NtkRrS
0WWk/i/FvPflqzeMOxp34F/y4n/UzKNTMFEwHQYDVR0OBBYEFFFAuyfUue1EDTYL
m2c0hHKUX/s5MB8GA1UdIwQYMBaAFFFAuyfUue1EDTYLm2c0hHKUX/s5MA8GA1Ud
EwEB/wQFMAMBAf8wCgYIKoZIzj0EAwIDRwAwRAIgeDiBzLZcbR6MpOb20cZwXhJL
YJGcTW9c7vZJ31fMuT0CIBfURDGYAQuVbfwgLfJGP2Rx3nu0GptH0XIDDGWZtnql
-----END CERTIFICATE-----"""

KEY = """-----BEGIN PRIVATE KEY-----
MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQgni8mFtr0gs9Nm8rR
jzDTjCtDLalS58WWT3iNW71iN1GhRANCAATWMYVeYBh8NSdSDGOJ8DDNfQI76m1i
wG6CLnklpwH7yrB3X2jH822RGtLRZaT+L8W89+WrN4w7GnfgX/Lif9TM
-----END PRIVATE KEY-----"""


def contexts():
    folder = tempfile.mkdtemp()
    for name, text in (("c.pem", CERT), ("k.pem", KEY)):
        with open(os.path.join(folder, name), "w") as handle:
            handle.write(text)
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(os.path.join(folder, "c.pem"), os.path.join(folder, "k.pem"))
    client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client.check_hostname = False
    client.verify_mode = ssl.CERT_NONE
    return server, client


def recv_wait(ss, timeout=1.0):
    deadline = time.monotonic() + timeout
    while True:
        try:
            return ss.recv(64)
        except ssl.SSLWantReadError:
            r, w = [ss], []
        except ssl.SSLWantWriteError:
            r, w = [], [ss]
        left = max(0, deadline - time.monotonic())
        if not any(select.select(r, w, [], left)):
            raise TimeoutError("no data before the select timeout")


def main():
    server_ctx, client_ctx = contexts()
    a, b = socket.socketpair()

    def reply():
        ss = server_ctx.wrap_socket(a, server_side=True)
        time.sleep(0.05)
        ss.sendall(b"pong:hello")
        time.sleep(0.2)
        ss.close()

    threading.Thread(target=reply, daemon=True).start()
    ss = client_ctx.wrap_socket(b, server_hostname="localhost")
    ss.setblocking(False)
    print("reply:", recv_wait(ss).decode())


if __name__ == "__main__":
    main()
