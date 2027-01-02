#!/usr/bin/env bats
# Real OpenSSL with disposable synthetic certificates; no OTS or handset.

setup() {
  helper="$BATS_TEST_DIRNAME/../../os/ftx-2027-iec/ftx-browser-tls.sh"
  ca="$BATS_TEST_TMPDIR/ca"
  host=ots.example.test
  mkdir "$ca"
  openssl req -x509 -newkey rsa:2048 -noenc -sha256 -days 100 \
    -subj /CN=Synthetic-FTX-CA -addext basicConstraints=critical,CA:TRUE \
    -addext keyUsage=critical,keyCertSign,cRLSign \
    -keyout "$ca/ca-do-not-share.key" -out "$ca/ca.pem" >/dev/null 2>&1
}

@test "optional browser leaf verifies against the existing CA and exports only the public root" {
  run sh "$helper" select "$ca" "$host"
  [ "$status" -ne 0 ]
  run sh "$helper" issue "$ca" "$host"
  [ "$status" -eq 0 ]
  run sh "$helper" select "$ca" "$host"
  [ "$status" -eq 0 ]
  [[ "$output" == *'ssl_certificate '* ]]
  [[ "$output" == *'ssl_certificate_key '* ]]
  [ "$(stat -c %a "$ca/ftx-browser/server.key")" = 600 ]
  sh "$helper" export-root "$ca" "$host" >"$ca/export.cer"
  openssl x509 -inform DER -in "$ca/export.cer" -out "$ca/export.pem"
  cmp "$ca/ca.pem" "$ca/export.pem"
  run sh "$helper" issue "$ca" "$host"
  [ "$status" -ne 0 ]
}

@test "browser TLS selection rejects a wrong hostname or mismatched key" {
  run sh "$helper" issue "$ca" "$host"
  [ "$status" -eq 0 ]
  run sh "$helper" select "$ca" ots.other.test
  [ "$status" -ne 0 ]
  openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 \
    -out "$ca/ftx-browser/server.key" >/dev/null 2>&1
  run sh "$helper" select "$ca" "$host"
  [ "$status" -ne 0 ]
  run sh "$helper" export-root "$ca" "$host"
  [ "$status" -ne 0 ]
}

@test "browser TLS helper rejects names that could inject OpenSSL configuration" {
  run sh "$helper" issue "$ca" 'ots.example.test,evil'
  [ "$status" -ne 0 ]
  [ ! -e "$ca/ftx-browser" ]
}

# Program Owner, 2027-01-01: people are given mule.local, for everything.
@test "a browser leaf names mule.local too, and renew replaces one that does not" {
  named() { openssl verify -CAfile "$ca/ca.pem" -verify_hostname "$1" "$ca/ftx-browser/server.pem"; }
  leaf_ending_in 80
  run named mule.local
  [ "$status" -ne 0 ]
  # A standby that takes over with an older copy still serves it.
  run sh "$helper" select "$ca" "$host"
  [ "$status" -eq 0 ]
  run sh "$helper" renew "$ca" "$host"
  [ "$status" -eq 0 ]
  named mule.local
  named "$host"
  cp "$ca/ftx-browser/server.pem" "$ca/kept.pem"
  run sh "$helper" renew "$ca" "$host"
  [ "$status" -eq 0 ]
  cmp "$ca/kept.pem" "$ca/ftx-browser/server.pem"
}

# A pair as an earlier issue made it, but ending in DAYS days.
leaf_ending_in() {
  mkdir -p "$ca/ftx-browser"
  openssl req -x509 -newkey rsa:2048 -noenc -sha256 -days "$1" -subj "/CN=$host" \
    -CA "$ca/ca.pem" -CAkey "$ca/ca-do-not-share.key" \
    -addext "subjectAltName=DNS:$host" -addext extendedKeyUsage=serverAuth \
    -keyout "$ca/ftx-browser/server.key" -out "$ca/ftx-browser/server.pem" >/dev/null 2>&1
}

@test "renew issues a browser leaf where there is none" {
  run sh "$helper" renew "$ca" "$host"
  [ "$status" -eq 0 ]
  run sh "$helper" select "$ca" "$host"
  [ "$status" -eq 0 ]
}

@test "renew keeps a browser leaf with time left" {
  run sh "$helper" issue "$ca" "$host"
  [ "$status" -eq 0 ]
  before=$(openssl x509 -in "$ca/ftx-browser/server.pem" -noout -serial)
  run sh "$helper" renew "$ca" "$host"
  [ "$status" -eq 0 ]
  [ "$(openssl x509 -in "$ca/ftx-browser/server.pem" -noout -serial)" = "$before" ]
}

@test "renew replaces a browser leaf near its end, and leaves no old key behind" {
  leaf_ending_in 5
  run sh "$helper" select "$ca" "$host"
  [ "$status" -eq 0 ]
  old_key=$(openssl pkey -in "$ca/ftx-browser/server.key" -pubout)
  run sh "$helper" renew "$ca" "$host"
  [ "$status" -eq 0 ]
  # The new leaf outlasts the renewal margin and has its own key.
  openssl x509 -in "$ca/ftx-browser/server.pem" -noout -checkend $((60 * 86400))
  [ "$(openssl pkey -in "$ca/ftx-browser/server.key" -pubout)" != "$old_key" ]
  run sh "$helper" select "$ca" "$host"
  [ "$status" -eq 0 ]
  [ "$(find "$ca" -name '*.key' ! -path "$ca/ftx-browser/*" ! -name ca-do-not-share.key | wc -l)" -eq 0 ]
}

@test "renew replaces a browser leaf that select no longer trusts" {
  # Long enough to pass the end-date check: only the name is wrong.
  mkdir -p "$ca/ftx-browser"
  openssl req -x509 -newkey rsa:2048 -noenc -sha256 -days 80 -subj /CN=ots.other.test \
    -CA "$ca/ca.pem" -CAkey "$ca/ca-do-not-share.key" \
    -addext subjectAltName=DNS:ots.other.test -addext extendedKeyUsage=serverAuth \
    -keyout "$ca/ftx-browser/server.key" -out "$ca/ftx-browser/server.pem" >/dev/null 2>&1
  run sh "$helper" renew "$ca" "$host"
  [ "$status" -eq 0 ]
  run sh "$helper" select "$ca" "$host"
  [ "$status" -eq 0 ]
}
