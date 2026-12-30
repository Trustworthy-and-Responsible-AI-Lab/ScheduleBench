# Makefile -- builds the `sched` executable.
# NOTE: recipe lines are indented with TAB characters (required by make).

CXX      ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o $@ $<

clean:
	rm -f sched

.PHONY: clean
