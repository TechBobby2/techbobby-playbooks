# Test certificates

These certificates and private keys are test-only, generated for local loopback tests in this
playbook. They are public test material: do not trust these CAs or keys and do not use them
anywhere else.

- `ca.pem` / `ca.key`: test CA (`CN=TB Test CA`).
- `server.pem` / `server.key`: localhost server certificate (`CN=localhost`, SAN `localhost` and
  `127.0.0.1`), signed by the test CA.
- `client.pem` / `client.key`: client certificate (`CN=tb-client`), signed by the test CA.
- `otherca.pem` / `otherca.key`: second test CA (`CN=Other CA`) used for an untrusted-CA case.
- `otherclient.pem` / `otherclient.key`: client certificate (`CN=other-client`) signed by
  `otherca.pem`.

The certificates were generated on 2026-12-18 and expire on 2027-01-17. If the live TLS tests run
after that date, regenerate them with the same subject names and SAN before running the tests.
