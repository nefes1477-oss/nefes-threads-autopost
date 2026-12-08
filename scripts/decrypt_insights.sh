#!/bin/sh
# Usage: decrypt_insights.sh <actions-log-file> <private.pem> > insights.json
set -e
t=$(mktemp -d)
sed -n '/BEGIN-KEY/,/END-KEY/p' "$1" | grep -v -e BEGIN-KEY -e END-KEY | sed 's/^[^ ]* //' | grep -v '^\s*$' | grep -v 'base64' | tail -1 | base64 -d > "$t/k.enc"
sed -n '/BEGIN-DATA/,/END-DATA/p' "$1" | grep -v -e BEGIN-DATA -e END-DATA | sed 's/^[^ ]* //' | grep -v '^\s*$' | grep -v 'base64' | tail -1 | base64 -d > "$t/d.enc"
openssl pkeyutl -decrypt -inkey "$2" -pkeyopt rsa_padding_mode:oaep -in "$t/k.enc" -out "$t/k.bin"
openssl enc -d -aes-256-cbc -pbkdf2 -pass file:"$t/k.bin" -in "$t/d.enc" | gunzip
rm -rf "$t"
