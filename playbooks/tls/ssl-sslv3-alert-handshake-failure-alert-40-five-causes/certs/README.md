# Test certificates

These certificates and private keys are test-only, generated locally by `generate.sh` (`openssl`)
for the loopback tests in this playbook, and never used in production. They are public test
material: do not trust these CAs or keys and do not use them anywhere else.

- `ca.pem` / `ca.key`: test CA (`CN=TB Test CA`).
- `server.pem` / `server.key`: localhost server certificate (`CN=localhost`, SAN `localhost` and
  `127.0.0.1`), signed by the test CA.
- `client.pem` / `client.key`: client certificate (`CN=tb-client`), signed by the test CA.
- `otherca.pem` / `otherca.key`: second test CA (`CN=Other CA`) used for an untrusted-CA case.
- `otherclient.pem` / `otherclient.key`: client certificate (`CN=other-client`) signed by
  `otherca.pem`.

The committed files were generated on 2026-12-18 and expire on 2027-01-17. If the live TLS tests run
after that date, or you need fresh files, run `./generate.sh` from this directory: it recreates all
ten files with the same subject names, SAN and a 30-day validity.
