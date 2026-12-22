# Voice in ATAK: first bench test

Owner test O-23, backlog B-44. A stretch goal for January 2027 (Program Owner,
2026-12-21), for development and test. **The exercise does not wait for it.**
Do O-1 and O-15 first if bench time is short.

**The question:** can one imported file set up voice in ATAK, so a person who has
joined types no second login? The answer decides the login design.

The background is in the note of 2026-12-21 under `docs/evidence/TBR-VOICE-01/`
on `main`. Status: `UNVERIFIED`. The server commands below ran on
Ubuntu 24.04 with Mumble server 1.5.517, on 2026-12-21, and `openssl` verified the
certificate chain. No phone has connected.

## What you need

- A PC with Debian or Ubuntu, and one Android phone on the same Wi-Fi.
- ATAK on the phone, and the Vx voice plugin built for that ATAK version. Record
  both versions.
- A second phone or a PC with a Mumble client, to hear the first one.

No MULE node, HaLow radio or OpenTAKServer is needed. Use a test callsign.

## 1. Start the server on the PC

Work outside the repository: this makes private keys. Set `IP` to the PC's own
address on the Wi-Fi. The package starts a server of its own on the same port, so
stop that one first.

```sh
sudo apt-get install -y mumble-server openssl
sudo systemctl disable --now mumble-server
IP=192.0.2.10
D=$(mktemp -d "$HOME/voice-test.XXXXXX"); cd "$D"
PW=$(openssl rand -hex 8); echo "voice password: $PW"

openssl req -x509 -newkey rsa:2048 -nodes -days 30 -keyout ca.key -out ca.pem \
  -subj "/CN=Voice test CA" -addext basicConstraints=critical,CA:TRUE \
  -addext keyUsage=critical,keyCertSign,cRLSign
openssl req -newkey rsa:2048 -nodes -keyout srv.key -out srv.csr \
  -subj "/CN=voice-test"
printf 'subjectAltName=IP:%s\nextendedKeyUsage=serverAuth\nbasicConstraints=CA:FALSE\n' \
  "$IP" >ext.cnf
openssl x509 -req -in srv.csr -CA ca.pem -CAkey ca.key -CAcreateserial \
  -days 30 -extfile ext.cnf -out srv.pem
cat srv.pem ca.pem >chain.pem
openssl x509 -in ca.pem -outform DER -out voice-test-ca.cer

cat >voice-test.ini <<EOF
database=$D/voice-test.sqlite
port=64738
serverpassword=$PW
sslCert=$D/chain.pem
sslKey=$D/srv.key
users=10
EOF
mumble-server -fg -ini voice-test.ini
```

Run it as an ordinary user, not root: as root the server changes to its own
account and cannot open the database. In a second terminal, in the same folder:

```sh
openssl s_client -connect "$IP:64738" -CAfile ca.pem -verify_ip "$IP" </dev/null |
  grep Verif
```

**Go** if it says `Verification: OK`. If the phone cannot connect later, check that
the PC's firewall allows port 64738, TCP and UDP.

## 2. Voice, set up by hand

This is the simple case. Do not go on until it works.

1. In ATAK: Settings > Tool Preferences > Specific Tool Preferences > Voice
   Preferences. Set the Mumble host, port 64738 and the password.
2. Connect **before** installing the certificate. Record what Vx shows. The
   Vx 1.7.8 guide says it should be refused.
3. Install `voice-test-ca.cer` on the phone as a CA certificate, and connect
   again. Record whether ATAK had to be restarted.
4. Make a Mumble mission, join a channel, and talk to the second device.

**Go** if both sides hear each other. Record the user name the server logs for
the phone. OpenTAKServer 1.8.4 expects `callsign---uid`; note only whether it has
that shape, not the callsign.

## 3. Voice, set up by a file

1. In Voice Preferences, choose Export plugin preference. Open the file and
   record the section name and each setting's key name and type.
2. The guide says the export leaves the password out. If no password key appears,
   record that and go to section 4. **Do not guess a key name.**
3. Clear the host and password in Vx, and check that it can no longer connect.
   Without this, a pass proves nothing.
4. Build a data package holding a `preference.pref` with the host, port and
   password under those key names, and a `MANIFEST/manifest.xml` that lists it.
   `with_map_sources` in `os/ftx-2027-iec/ftx_person.py` shows the layout.
5. Import it in ATAK, restart ATAK, and connect. Type nothing.

**Go** if voice works after the import alone. Repeat once with a wrong password in
the file: it must be refused, which shows that the file's password is the one used.

## 4. What the result decides

| Result | Next |
| --- | --- |
| Section 3 passes | Add the voice settings to each person's Android connection file. |
| The host and port import, but not the password | The server has to recognise the phone another way, such as the certificate Vx makes for itself. That is new code: size it before starting. |
| Nothing imports | Voice needs hand setup on each phone, which misses the requirement. Take it back to the Program Owner. |
| Section 2 fails with the CA installed | Stop. Record the Vx and ATAK versions and the message. |

## 5. Send back

- ATAK, Vx and Android versions, and the phone model.
- What each step showed, and the setting names from section 3.
- **Never the password, a key, the callsign or the phone's identifier.** Remove
  them from screenshots and from the exported file.

Then remove the test CA from the phone, stop the server, and delete the
`voice-test` folder.
