# Content Credentials (C2PA)

Every JPEG gets a signed [C2PA](https://c2pa.org) manifest. It records that the
file was converted from the TIFF, names you as the author (if `author` is set),
and links back to the TIFF as the parent. If the TIFF already carries Content
Credentials (Capture One can add them on export), that history is chained in.
Anyone can inspect it at <https://contentcredentials.org/verify>.

## Who signs it

| Setup | Viewers show the signer as |
|---|---|
| No key configured (default) | **C2PA Test Signing Cert**: c2patool's built-in development certificate |
| Your own CA + signing certificate (below) | **Your name**, flagged as not on the C2PA trust list |
| Certificate from a CA on the [C2PA trust list](https://opensource.contentauthenticity.org/docs/conformance/trust-lists/) | Your name, fully trusted |

c2patool **rejects self-signed certificates**: you get `Error: embedding
manifest` or `COSE error parsing certificate`. It needs a signing certificate
issued by a CA, with `digitalSignature` key usage and an
`emailProtection` extended key usage.

## Making your own certificate

From the repo folder, in Git Bash (Windows) or Terminal (macOS):

```bash
./scripts/make-signing-cert.sh "Your Name" c2pa-keys
```

This creates a personal CA and a signing certificate issued by it, then prints
the lines to add to your `TIFF-to-JPEGli.toml`:

```toml
[c2pa]
private_key = "c2pa-keys/signer.key"
sign_cert = "c2pa-keys/chain.pem"
required = true      # optional: fail rather than produce unsigned JPEGs
```

Paths are relative to the `.toml` file. Keep `ca.key` somewhere safe and
offline. The `.gitignore` excludes `*.key` and `*.pem`, but don't keep keys
inside the repo folder anyway.

## Timestamps

Set `timestamp_url` (e.g. `http://timestamp.digicert.com`) to have a timestamp
authority countersign each manifest. The signature then stays verifiable after
your certificate expires. It needs an internet connection during conversion.

## HEIC

HEICs are signed too. c2patool 0.9.12 corrupts a HEIC that ExifTool has
already edited: the result won't open in libheif-based apps such as XnView.
So the HEIF converter writes the metadata into the intermediate PNG before
encoding, and reads every signed HEIC back with `heif-info` before using it.
If that check fails, the file is kept unsigned (or the conversion fails, if
`required = true`).

## Why signing happens last

The signature covers the file's bytes, so any edit after signing (even a
metadata tweak) invalidates it. The tool copies metadata, signs, and then only
changes file-system attributes (dates, NTFS permissions), which aren't part of
the file's contents.
