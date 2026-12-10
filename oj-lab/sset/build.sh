#!/bin/bash
# Stress set (node-stress-1, oj_context.md 15.14): C++ only, same flags as config/languages.yaml.
set -e
cd "$(dirname "$0")"; mkdir -p bin
for f in subs/*.cpp; do g++ -O2 -std=c++20 -o "bin/$(basename "${f%.cpp}")" "$f"; done
echo "built: $(ls bin | wc -l) files"
