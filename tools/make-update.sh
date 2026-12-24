#!/bin/sh
# Makes the three files of an update from the last commit: the package, update.json and its signature. It publishes nothing.
# Usage: tools/make-update.sh KEY FOLDER "What is new, one line each" ...
# KEY is the private key that belongs to server/update-key.pub. It never goes into this repository or onto a website.
set -eu
[ $# -ge 3 ] || { sed -n 2,4p "$0" >&2; exit 2; }
KEY=$1 OUT=$2; shift 2
cd "$(dirname "$0")/.."
V=$(git show HEAD:server/berry_alive.py | sed -n "s/^VERSION = '\(.*\)'$/\1/p")
F=berry-alive-$V.tar.gz
mkdir -p "$OUT"
git archive --format=tar --prefix=berry-alive/ HEAD | gzip -9n > "$OUT/$F"
python3 - "$V" "$OUT/$F" "$@" > "$OUT/update.json" <<'PY'
import hashlib, json, os, sys
b = open(sys.argv[2], 'rb').read()
print(json.dumps({'version': sys.argv[1], 'file': os.path.basename(sys.argv[2]), 'size': len(b), 'sha256': hashlib.sha256(b).hexdigest(), 'new': sys.argv[3:]}, indent=1))
PY
rm -f "$OUT/update.json.sig"
ssh-keygen -q -Y sign -f "$KEY" -n berry-alive-update "$OUT/update.json"
ssh-keygen -Y verify -f server/update-key.pub -I berry-alive -n berry-alive-update -s "$OUT/update.json.sig" < "$OUT/update.json"
echo "Version $V is ready in $OUT. Put $F there first, and update.json with its signature last."
