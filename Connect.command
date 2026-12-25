#!/bin/zsh -f
set -eu
cd "${0:A:h}"
exec .venv/bin/python -I -B launch.py connect
