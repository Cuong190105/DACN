#!/bin/bash
set -e
cd "$(dirname "$0")"; mkdir -p bin
for f in subs/*.cpp; do g++ -O2 -std=c++20 -o "bin/$(basename "${f%.cpp}")" "$f"; done
javac -nowarn -d bin subs/*.java 2>&1 | grep -v "^Note:" || true
cp subs/*.py bin/
echo "built: $(ls bin | wc -l) files"
