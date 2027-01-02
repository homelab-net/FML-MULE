#!/bin/sh
# Optional FTX browser TLS leaf, using the existing OTS exercise CA.
# 'renew' makes a new leaf when there is none, when it no longer verifies, or
# when it ends within RENEW_DAYS; install.sh runs it at every install.
# 'tak' renews the TAK server's own certificate, with the same key, for the name
# phones are given. No private key is exported.
set -eu

usage() {
  echo 'usage: ftx-browser-tls.sh issue|renew|tak|select|export-root CA_DIR ots.DOMAIN' >&2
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
# The address people type (ftx_look.WEB). Every new leaf names it beside $host, and
# renew replaces a leaf that does not. select takes one without it, so that a standby
# which takes over with an older copy still serves $host.
web=mule.local
# A short, locally renewable exercise leaf; not a production lifetime.
LEAF_DAYS=90
RENEW_DAYS=30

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

# Issue a new leaf and key into DIR, which must not exist yet.
make_leaf() {
  out=$1
  mkdir "$out"
  printf '%s\n' 'basicConstraints=critical,CA:FALSE' \
    'keyUsage=critical,digitalSignature,keyEncipherment' \
    'extendedKeyUsage=serverAuth' "subjectAltName=DNS:$host,DNS:$web" >"$out/extensions"
  openssl req -new -newkey rsa:2048 -noenc -sha256 -subj "/CN=$host" \
    -keyout "$out/server.key" -out "$out/server.csr"
  openssl x509 -req -sha256 -days "$LEAF_DAYS" -in "$out/server.csr" \
    -CA "$ca/ca.pem" -CAkey "$ca/ca-do-not-share.key" \
    -set_serial "0x$(openssl rand -hex 16)" -extfile "$out/extensions" \
    -out "$out/server.pem"
  valid_pair "$out"
  rm "$out/extensions" "$out/server.csr"
  chmod 0600 "$out/server.key"
}

case "$mode" in
  issue)
    # The OTS CA key is normally encrypted. OpenSSL prompts locally; the
    # passphrase is not in argv, a file created by this tool, or its output.
    [ ! -e "$pair" ] || { echo 'Browser pair already exists; use renew.' >&2; exit 1; }
    umask 077
    temp=$(mktemp -d "$ca/.ftx-browser.XXXXXX")
    trap 'rm -rf "$temp"' EXIT
    make_leaf "$temp/new"
    mv -T "$temp/new" "$pair"
    ;;
  renew)
    # Nothing reissued the leaf before 2026-12-21, so a host set up more than
    # 90 days before the exercise served an expired certificate on 443.
    if [ -e "$pair" ] && valid_pair "$pair" 2>/dev/null &&
      openssl verify -CAfile "$ca/ca.pem" -verify_hostname "$web" "$pair/server.pem" >/dev/null 2>&1 &&
      openssl x509 -in "$pair/server.pem" -noout -checkend $((RENEW_DAYS * 86400)) >/dev/null; then
      echo 'Browser leaf has time left.' >&2
      exit 0
    fi
    umask 077
    temp=$(mktemp -d "$ca/.ftx-browser.XXXXXX")
    trap 'rm -rf "$temp"' EXIT
    make_leaf "$temp/new"
    # The old pair, key included, goes with the temporary directory.
    [ ! -e "$pair" ] || mv -T "$pair" "$temp/old"
    mv -T "$temp/new" "$pair" || { mv -T "$temp/old" "$pair"; exit 1; }
    ;;
  tak)
    # OpenTAKServer makes this certificate for "opentakserver" and 10 years. A
    # phone told ots.DOMAIN refuses it, and an iPhone takes 825 days at most
    # (BB-56). Same key and authority, so nothing enrolled before is affected.
    tak="$ca/certs/opentakserver/opentakserver"
    days=800
    if openssl verify -CAfile "$ca/ca.pem" -verify_hostname "$host" "$tak.pem" >/dev/null 2>&1; then
      echo 'TAK certificate already suits this name.' >&2
      exit 0
    fi
    umask 077
    temp=$(mktemp -d "$ca/.ftx-tak.XXXXXX")
    trap 'rm -rf "$temp"' EXIT
    printf '%s\n' 'basicConstraints=critical,CA:FALSE' \
      'keyUsage=critical,digitalSignature,keyEncipherment' \
      'extendedKeyUsage=serverAuth,clientAuth' \
      "subjectAltName=DNS:$host,DNS:opentakserver" >"$temp/extensions"
    subject=$(openssl x509 -in "$tak.pem" -noout -subject -nameopt compat | sed 's/^subject=//')
    openssl req -new -sha256 -key "$tak.nopass.key" -subj "$subject" -out "$temp/tak.csr"
    openssl x509 -req -sha256 -days "$days" -in "$temp/tak.csr" \
      -CA "$ca/ca.pem" -CAkey "$ca/ca-do-not-share.key" -passin stdin \
      -set_serial "0x$(openssl rand -hex 16)" -extfile "$temp/extensions" \
      -out "$temp/tak.pem"
    openssl verify -CAfile "$ca/ca.pem" -verify_hostname "$host" "$temp/tak.pem" >/dev/null
    # The authority follows its certificate, as OpenTAKServer writes it.
    cat "$ca/ca.pem" >>"$temp/tak.pem"
    # Kept once, to go back to.
    [ -e "$tak.pem.before-ftx" ] || cp -p "$tak.pem" "$tak.pem.before-ftx"
    chown --reference="$tak.pem" "$temp/tak.pem"
    chmod 0644 "$temp/tak.pem"
    mv -T "$temp/tak.pem" "$tak.pem"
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
