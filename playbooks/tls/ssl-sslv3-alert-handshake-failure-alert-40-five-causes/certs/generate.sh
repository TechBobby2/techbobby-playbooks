#!/usr/bin/env bash
# Regenerate the certificates and keys in this directory (RSA 2048, SHA-256, 30 days).
# They are test-only material for this playbook's loopback tests and are never used in production.
set -euo pipefail
cd "$(dirname "$0")"

DAYS=30

# Test CA, and a second CA for the untrusted-CA case
openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days "$DAYS" \
    -keyout ca.key -out ca.pem -subj "/CN=TB Test CA" \
    -addext "basicConstraints=critical,CA:TRUE"
openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days "$DAYS" \
    -keyout otherca.key -out otherca.pem -subj "/CN=Other CA" \
    -addext "basicConstraints=critical,CA:TRUE"

# Localhost server certificate signed by the test CA
openssl req -new -newkey rsa:2048 -nodes -sha256 \
    -keyout server.key -out server.csr -subj "/CN=localhost"
openssl x509 -req -sha256 -days "$DAYS" -in server.csr \
    -CA ca.pem -CAkey ca.key -CAcreateserial -out server.pem \
    -extfile <(printf "subjectAltName=DNS:localhost,IP:127.0.0.1\n")

# Client certificate signed by the test CA
openssl req -new -newkey rsa:2048 -nodes -sha256 \
    -keyout client.key -out client.csr -subj "/CN=tb-client"
openssl x509 -req -sha256 -days "$DAYS" -in client.csr \
    -CA ca.pem -CAkey ca.key -CAcreateserial -out client.pem

# Client certificate signed by the other CA
openssl req -new -newkey rsa:2048 -nodes -sha256 \
    -keyout otherclient.key -out otherclient.csr -subj "/CN=other-client"
openssl x509 -req -sha256 -days "$DAYS" -in otherclient.csr \
    -CA otherca.pem -CAkey otherca.key -CAcreateserial -out otherclient.pem

rm -f server.csr client.csr otherclient.csr ca.srl otherca.srl
