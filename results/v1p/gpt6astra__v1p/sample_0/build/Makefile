CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra
LDFLAGS ?=

.PHONY: all clean test

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) sched.cpp -o $@ $(LDFLAGS)

test: sched
	python3 tests.py

clean:
	rm -f sched
