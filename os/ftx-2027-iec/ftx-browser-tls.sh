#!/bin/sh
# Optional FTX browser TLS leaf, using the existing OTS exercise CA.
# Never replace the native TAK certificate or export any private key.
set -eu

usage() {
  echo 'usage: ftx-browser-tls.sh issue|select|export-root CA_DIR ots.DOMAIN' >&2
  exit 2
}
[ "$#" -eq 3 ] || usage
mode=$1
ca=$2
host=$3
# A DNS name only: never let a deployment name inject OpenSSL config fields.
case "$host" in ots.*) ;; *) usage ;; esac
[ "${#host}" -le 253 ] || usage
printf '%s\n' "$host" | grep -Eq '^([a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$' || usage
pair="$ca/ftx-browser"

valid_pair() {
  dir=$1
  [ -s "$dir/server.pem" ] && [ -s "$dir/server.key" ] || return 1
  openssl verify -CAfile "$ca/ca.pem" -purpose sslserver \
    -verify_hostname "$host" "$dir/server.pem" >/dev/null || return 1
  openssl x509 -in "$dir/server.pem" -noout -ext subjectAltName |
    grep -q 'DNS:' || return 1
  cert_pub=$(openssl x509 -in "$dir/server.pem" -noout -pubkey) || return 1
  key_pub=$(openssl pkey -in "$dir/server.key" -pubout) || return 1
  [ "$cert_pub" = "$key_pub" ]
}

case "$mode" in
  issue)
    # The OTS CA key is normally encrypted. OpenSSL prompts locally; the
    # passphrase is not in argv, a file created by this tool, or its output.
    [ ! -e "$pair" ] || { echo 'Browser pair already exists; validate or archive it first.' >&2; exit 1; }
    umask 077
    temp=$(mktemp -d "$ca/.ftx-browser.XXXXXX")
    trap 'rm -rf "$temp"' EXIT
    printf '%s\n' 'basicConstraints=critical,CA:FALSE' \
      'keyUsage=critical,digitalSignature,keyEncipherment' \
      'extendedKeyUsage=serverAuth' "subjectAltName=DNS:$host" >"$temp/extensions"
    openssl req -new -newkey rsa:2048 -noenc -sha256 -subj "/CN=$host" \
      -keyout "$temp/server.key" -out "$temp/server.csr"
    # A short, locally renewable exercise leaf; not a production lifetime.
    openssl x509 -req -sha256 -days 90 -in "$temp/server.csr" \
      -CA "$ca/ca.pem" -CAkey "$ca/ca-do-not-share.key" \
      -set_serial "0x$(openssl rand -hex 16)" -extfile "$temp/extensions" \
      -out "$temp/server.pem"
    valid_pair "$temp"
    rm "$temp/extensions" "$temp/server.csr"
    chmod 0600 "$temp/server.key"
    mv -T "$temp" "$pair"
    ;;
  select)
    # Print a replacement nginx snippet only for a valid name, chain and key.
    valid_pair "$pair"
    printf 'ssl_certificate "%s/server.pem";\nssl_certificate_key "%s/server.key";\n' "$pair" "$pair"
    ;;
  export-root)
    valid_pair "$pair"
    # Only the public CA certificate, in a phone-importable format.
    openssl x509 -in "$ca/ca.pem" -outform DER
    ;;
  *) usage ;;
esac
