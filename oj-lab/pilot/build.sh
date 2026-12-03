#!/bin/bash
# Compile all pilot submissions into bin/ (C++: g++ -O2 -std=c++20 static-free; Java: javac).
set -e
cd "$(dirname "$0")"; mkdir -p bin
for f in subs/*.cpp; do g++ -O2 -std=c++20 -o "bin/$(basename "${f%.cpp}")" "$f"; done
javac -d bin subs/*.java
cp subs/*.py bin/
echo "built: $(ls bin | wc -l) files"
