#!/bin/sh
# Drive the fresh card rehearsal against blank Debian 13 virtual machines.
#
# Usage, from the PC that runs the virtual machines (no root needed here):
#   fresh-card-rehearsal.sh check DEST            is DEST a rehearsal VM? change nothing
#   fresh-card-rehearsal.sh install DEST          the Quick start's one line on DEST
#   fresh-card-rehearsal.sh area FILE             print the exercise area from FILE
#   fresh-card-rehearsal.sh teardown DEST         ftx_teardown.py plan, then run --yes
#
# DEST is an ssh destination (as in `ssh DEST`) whose login may use `sudo -n`.
# The steps are in docs/experiments/ftx-2027-iec/FRESH-CARD-REHEARSAL.md.
#
# Every command that reaches DEST first checks, over ssh, that DEST is a
# virtual machine made for this rehearsal, and refuses otherwise:
#   - DEST is not a node address (10.77.0.N on the exercise network,
#     169.254.77.N on a node's cable), so a real node is never named;
#   - `systemd-detect-virt --vm` on DEST names a hypervisor. systemd's manual:
#     "--vm  Only detects hardware virtualization." and, when none is found,
#     it prints "none" and exits non-zero;
#   - DEST is not a Raspberry Pi (/proc/device-tree/model);
#   - DEST holds the file /etc/fml-rehearsal-vm, which the person who made
#     the VM put there. Nothing in this repository creates it.
#
# FTX_BRANCH (default ftx-2027-iec) is the branch the one line installs; it
# has to be on GitHub, as it is for the Quick start.
#
# The area FILE lives outside the repository. It holds three lines:
#   lat=<decimal degrees>  lon=<decimal degrees>  name=<a label>
# The repository's own example is the invented place near 39.2, -98.4.
set -eu

BRANCH=${FTX_BRANCH:-ftx-2027-iec}
LINE="https://raw.githubusercontent.com/homelab-net/FML-MULE/$BRANCH/os/ftx-2027-iec/bootstrap.sh"
MARK=/etc/fml-rehearsal-vm

usage() {
  sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//' >&2
  exit 2
}

die() {
  echo "fresh-card-rehearsal: $*" >&2
  exit 1
}

# Refuse a destination that names a node by its exercise or cable address.
refuse_node_address() {
  host=${1#*@}
  case $host in
    10.77.0.* | 169.254.77.*)
      die "refused: $host is a node address; point this at a rehearsal VM"
      ;;
    "")
      die "refused: no destination given"
      ;;
  esac
}

# The checks on DEST itself. Prints what it found; exits non-zero on a refusal.
check_vm() {
  refuse_node_address "$1"
  # The remote script is one string so that ssh sends it unchanged.
  found=$(ssh -o BatchMode=yes "$1" "
    virt=\$(systemd-detect-virt --vm 2>/dev/null) || virt=none
    model=\$(tr -d '\\000' </proc/device-tree/model 2>/dev/null) || model=
    if [ -f $MARK ]; then mark=yes; else mark=no; fi
    . /etc/os-release 2>/dev/null || true
    echo \"virt=\$virt\"
    echo \"model=\$model\"
    echo \"mark=\$mark\"
    echo \"os=\${ID:-unknown}-\${VERSION_ID:-unknown}\"
  ") || die "refused: cannot reach $1 over ssh"
  echo "$found"
  echo "$found" | grep -q '^virt=none$' &&
    die "refused: $1 is not a virtual machine"
  echo "$found" | grep -q '^virt=.' ||
    die "refused: $1 did not say what it runs on"
  echo "$found" | grep -qi '^model=.*raspberry' &&
    die "refused: $1 is a Raspberry Pi"
  echo "$found" | grep -q '^mark=yes$' ||
    die "refused: $1 has no $MARK; make it only on a rehearsal VM"
  echo "$found" | grep -q '^os=debian-13$' ||
    echo "fresh-card-rehearsal: note: $1 is not Debian 13" >&2
  return 0
}

read_area() {
  file=$1
  [ -r "$file" ] || die "cannot read the area file $file"
  here=$(cd "$(dirname "$0")/../.." && pwd -P)
  there=$(cd "$(dirname "$file")" && pwd -P)
  case $there/ in
    "$here"/*) die "refused: the area file is inside the repository; keep it outside" ;;
  esac
  lat=$(sed -n 's/^lat=//p' "$file")
  lon=$(sed -n 's/^lon=//p' "$file")
  name=$(sed -n 's/^name=//p' "$file")
  printf '%s\n' "$lat" | grep -Eq '^-?[0-9]{1,2}(\.[0-9]+)?$' ||
    die "the area file needs lat=<decimal degrees>"
  printf '%s\n' "$lon" | grep -Eq '^-?[0-9]{1,3}(\.[0-9]+)?$' ||
    die "the area file needs lon=<decimal degrees>"
  echo "Type this in the setup page's area step (latitude, longitude):"
  echo "$lat, $lon"
  [ -z "$name" ] || echo "($name)"
}

[ $# -ge 2 ] || usage
cmd=$1
dest=$2

case $cmd in
  check)
    check_vm "$dest"
    echo "fresh-card-rehearsal: $dest is a rehearsal VM"
    ;;
  install)
    check_vm "$dest" >/dev/null
    # The Quick start's line, unchanged but for the branch.
    ssh -o BatchMode=yes "$dest" \
      "curl -fsSL '$LINE' | sudo -n env FML_FTX_BRANCH='$BRANCH' sh"
    ;;
  area)
    read_area "$dest"
    ;;
  teardown)
    check_vm "$dest" >/dev/null
    # bootstrap.sh clones to /opt/fml-ftx/src, and the installed units run
    # from /opt/fml-ftx/repo (the guide's section 13). Use whichever exists.
    tool=os/ftx-2027-iec/ftx_teardown.py
    find="for d in /opt/fml-ftx/src /opt/fml-ftx/repo; do
      [ -f \$d/$tool ] && { echo \$d/$tool; exit 0; }; done; exit 1"
    path=$(ssh -o BatchMode=yes "$dest" "$find") ||
      die "no FTX install found on $dest"
    ssh -o BatchMode=yes "$dest" "sudo -n python3 '$path' plan"
    ssh -o BatchMode=yes "$dest" "sudo -n python3 '$path' run --yes"
    ;;
  *)
    usage
    ;;
esac
