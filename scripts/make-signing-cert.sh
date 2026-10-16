#!/usr/bin/env bash
# Creates your own Content Credentials (C2PA) signing certificate.
#
#   ./scripts/make-signing-cert.sh "Your Name" [output-folder]
#
# Runs in Git Bash on Windows or Terminal on macOS (needs openssl).
#
# c2patool rejects self-signed certificates, so this makes a small personal
# CA and uses it to issue a signing certificate, which is what C2PA expects.
# Content Credentials viewers will show your name as the issuer instead of
# "C2PA Test Signing Cert". They will still flag it as not on the public
# C2PA trust list; only a certificate from a listed CA avoids that.
set -euo pipefail
export MSYS_NO_PATHCONV=1  # stop Git Bash rewriting "/CN=..." into a Windows path

NAME="${1:?Usage: $0 \"Your Name\" [output-folder]}"
OUT="${2:-c2pa-keys}"
mkdir -p "$OUT"
cd "$OUT"
if [[ -e signer.key || -e ca.key ]]; then
  echo "Keys already exist in $(pwd); refusing to overwrite them." >&2
  exit 1
fi

cat > openssl.cnf <<'EOF'
[ca_ext]
basicConstraints = critical,CA:TRUE
keyUsage = critical,keyCertSign,cRLSign
subjectKeyIdentifier = hash
[signer_ext]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature
extendedKeyUsage = emailProtection
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid,issuer
EOF

# 1. Personal CA (10 years). Only needed to issue new signing certificates.
openssl ecparam -name prime256v1 -genkey -noout -out ca.key
openssl req -new -x509 -key ca.key -sha256 -days 3650 -config openssl.cnf -extensions ca_ext \
  -subj "/CN=$NAME Photo CA/O=$NAME" -out ca.pem

# 2. Signing certificate issued by that CA (5 years).
openssl ecparam -name prime256v1 -genkey -noout -out signer.ec.key
openssl pkcs8 -topk8 -nocrypt -in signer.ec.key -out signer.key
rm signer.ec.key
openssl req -new -key signer.key -subj "/CN=$NAME/O=$NAME" -out signer.csr
openssl x509 -req -in signer.csr -CA ca.pem -CAkey ca.key -CAcreateserial -sha256 -days 1825 \
  -extfile openssl.cnf -extensions signer_ext -out signer.pem
rm signer.csr

# 3. c2patool wants the signing certificate followed by the CA that issued it.
cat signer.pem ca.pem > chain.pem

cat <<EOF

Created in $(pwd):
  signer.key   private signing key   -> c2pa.private_key
  chain.pem    certificate chain     -> c2pa.sign_cert
  ca.key       CA private key: back it up somewhere safe, offline. Only needed to issue new certificates.

Add this to your TIFF-to-JPEGli.toml (paths are relative to the .toml):

  [c2pa]
  private_key = "$OUT/signer.key"
  sign_cert = "$OUT/chain.pem"

Never commit or share the .key files.
EOF
