CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra -Wpedantic
LDFLAGS ?=

.PHONY: all test clean

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) sched.cpp -o sched $(LDFLAGS)

test: sched
	python3 tests.py

clean:
	rm -f sched
