#!/bin/sh
# Usage: decrypt_insights.sh <actions-log-file> <private.pem> > insights.json
set -e
t=$(mktemp -d)
grab() { awk -v m="$1" '{sub(/^[^ ]+ /,"")} f{print; exit} $0==m{f=1}' "$2"; }
grab BEGIN-KEY "$1" | base64 -d > "$t/k.enc"
grab BEGIN-DATA "$1" | base64 -d > "$t/d.enc"
openssl pkeyutl -decrypt -inkey "$2" -pkeyopt rsa_padding_mode:oaep -in "$t/k.enc" -out "$t/k.bin"
openssl enc -d -aes-256-cbc -pbkdf2 -pass file:"$t/k.bin" -in "$t/d.enc" | gunzip
rm -rf "$t"
