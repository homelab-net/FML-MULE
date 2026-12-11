#!/bin/bash
# TAK Server 5.8 bench evaluation STANDBY on pi-mule-2, sharing pi-mule-1's CA (Debian 13 arm64). Bench only:
# run side by side with OpenTAKServer for a decision packet against FML-ADR-032.
# Nothing here is a MULE baseline. Run as root. Log: /var/log/fml-takserver-install.log
set -euo pipefail
LOG=/var/log/fml-takserver-install.log
exec > >(tee -a "$LOG") 2>&1
DEB=/home/mule_admin/takserver_5.8-RELEASE92_all.deb
SECRETS=/root/fml-takserver-bench.secrets
export DEBIAN_FRONTEND=noninteractive
step() { echo; echo "== $(date +%T) $*"; }

step "preflight"
echo "369a7910a16949e802087e653ed580ac1eafc818c666dcb6aa9576da94867408  $DEB" | sha256sum -c -
for p in 8089 8443 8446 5432; do ss -ltnH "( sport = :$p )" | grep -q . && { echo "FAIL: port $p already in use"; exit 1; }; done

step "vendor repositories: Adoptium (Temurin 17) and PostgreSQL (18 + PostGIS)"
apt-get update -q
apt-get install -y -q ca-certificates curl gpg equivs
curl -fsSL https://packages.adoptium.net/artifactory/api/gpg/key/public | gpg --dearmor --yes -o /usr/share/keyrings/adoptium.gpg
echo "deb [signed-by=/usr/share/keyrings/adoptium.gpg] https://packages.adoptium.net/artifactory/deb trixie main" >/etc/apt/sources.list.d/adoptium.list
curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc | gpg --dearmor --yes -o /usr/share/keyrings/pgdg.gpg
echo "deb [signed-by=/usr/share/keyrings/pgdg.gpg] https://apt.postgresql.org/pub/repos/apt trixie-pgdg main" >/etc/apt/sources.list.d/pgdg.list
gpg --show-keys --with-fingerprint /usr/share/keyrings/adoptium.gpg /usr/share/keyrings/pgdg.gpg 2>/dev/null | grep -E "^ +[0-9A-F ]{40,}|^uid"
apt-get update -q
apt-get install -y -q temurin-17-jdk postgresql-18 postgresql-18-postgis-3 openssl bc

step "shim: takserver Depends openjdk-17-jdk, which trixie lacks; satisfy it with Temurin 17"
if ! dpkg -s openjdk-17-jdk >/dev/null 2>&1; then
  W=$(mktemp -d)
  cat >"$W/shim" <<'E'
Section: misc
Priority: optional
Standards-Version: 3.9.2
Package: openjdk-17-jdk
Version: 17.0.0~fml-shim1
Depends: temurin-17-jdk
Description: FML bench shim satisfying takserver's openjdk-17-jdk dependency with Temurin 17
E
  (cd "$W" && equivs-build shim >/dev/null && dpkg -i openjdk-17-jdk_*.deb)
fi

step "install takserver package"
apt-get install -y -q "$DEB" </dev/null || true
dpkg -s takserver | grep -E "^(Status|Version)"

step "database: generated password, schema"
if [ ! -s "$SECRETS" ]; then
  umask 077
  { echo "DB_PASS=$(openssl rand -hex 16)"; echo "CAPASS=atakatak  # TAK default; bench only, never ship"; } >"$SECRETS"
fi
umask 022  # the 077 above is for the secrets file only; CoreConfig.xml must reach tak
DB_PASS=$(sed -n 's/^DB_PASS=//p' "$SECRETS")
systemctl enable --now postgresql
envpass="$DB_PASS" /opt/tak/db-utils/takserver-setup-db.sh </dev/null
[ -f /opt/tak/CoreConfig.xml ] || cp /opt/tak/CoreConfig.example.xml /opt/tak/CoreConfig.xml
sed -i -E "/<connection url=\"jdbc:postgresql/ s/password=\"[^\"]*\"/password=\"$DB_PASS\"/" /opt/tak/CoreConfig.xml
chown tak:tak /opt/tak/CoreConfig.xml && chmod 600 /opt/tak/CoreConfig.xml
# The package's postinst may already have created martiuser with its own
# password, in which case the setup above leaves it unchanged. Align it.
su - postgres -c "psql -q -v ON_ERROR_STOP=1 -d cot" <<SQL
ALTER ROLE martiuser WITH PASSWORD '$DB_PASS';
SQL
grep -c "jdbc:postgresql" /opt/tak/CoreConfig.xml

step "certificates: staged shared-trust bundle from the bench CA on pi-mule-1 (CA private key not present here)"
install -d -o tak -g tak -m 750 /opt/tak/certs/files
tar -xzf /home/mule_admin/b-certs.tgz -C /opt/tak/certs/files
mv -f /opt/tak/certs/files/takserver-b.jks /opt/tak/certs/files/takserver.jks
cp -f /opt/tak/certs/files/truststore-root.jks /opt/tak/certs/files/fed-truststore.jks
chown -R tak:tak /opt/tak/certs/files && chmod 640 /opt/tak/certs/files/*
ls /opt/tak/certs/files | tr "
" " "; echo

step "start"
systemctl daemon-reload
systemctl enable takserver
systemctl restart takserver
for i in $(seq 1 60); do ss -ltnH "( sport = :8089 )" | grep -q . && break; sleep 10; done
ss -ltnH | awk '{print $4}' | grep -E ":(8089|8443|8446)$" || echo "WARN: TAK ports not listening yet"
java -jar /opt/tak/utils/UserManager.jar certmod -A /opt/tak/certs/files/admin.pem || echo "WARN: admin enable deferred; rerun once the API is up"

step "footprint snapshot (CPU numbers untrustworthy: node is under-voltage)"
vcgencmd get_throttled || true
free -m
ps -eo rss,pcpu,args --sort=-rss | awk 'NR==1 || /java|postgres/' | head -12 | cut -c1-150
echo; echo "== done $(date -Is). Secrets (root only): $SECRETS"
