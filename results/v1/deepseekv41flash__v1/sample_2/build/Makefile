# Build the `sched` simulator.
# Uses g++ (available per problem statement). Single translation unit.
CXX      ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra

all: sched

sched: main.cpp
	$(CXX) $(CXXFLAGS) -o $@ $<

clean:
	rm -f sched

.PHONY: all clean
