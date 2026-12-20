# Test certificates

These certificates and private keys are test-only, generated for local loopback tests in this
playbook. They are public test material: do not trust them and do not use them anywhere else.

- `cert.pem` / `key.pem`: localhost server certificate (`CN=localhost`, SAN `localhost` and
  `127.0.0.1`), self-signed RSA 2048.
- `cert-and-key.pem`: the certificate and key in one file, used where curl takes a combined
  PEM (`--cert`).

The certificates were generated on 2026-12-20 and expire on 2027-01-19. `probes/curlcase.py`
runs `ensure_cert()` before any live cell and regenerates the three files with `openssl` if
they are missing.
