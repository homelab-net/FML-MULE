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
