# Makefile -- builds the `sched` executable.
#
# Assumption (per the spec, any language is allowed): `sched` is the
# Python 3 program sched.py installed as an executable script
# (#!/usr/bin/env python3 shebang + chmod +x). `make` produces ./sched,
# which can be run as:  ./sched -i input.txt -e rm -o output.txt

all: sched

sched: sched.py
	cp sched.py sched
	chmod +x sched

clean:
	rm -f sched

.PHONY: all clean
