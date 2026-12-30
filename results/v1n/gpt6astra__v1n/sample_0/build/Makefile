CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra
CPPFLAGS ?=
LDFLAGS ?=
LDLIBS ?=

.PHONY: all clean test

all: sched

sched: sched.cpp
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) sched.cpp $(LDFLAGS) $(LDLIBS) -o $@

test: sched
	python3 tests.py

clean:
	rm -f sched
