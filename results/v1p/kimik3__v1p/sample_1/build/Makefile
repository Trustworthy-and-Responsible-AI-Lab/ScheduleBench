# Makefile for the RM / EDF real-time scheduling simulator.
# `make` builds the executable named `sched` required by the spec.
# (recipe lines must start with a TAB, as make requires)

CXX      ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o sched sched.cpp

clean:
	rm -f sched

.PHONY: clean
