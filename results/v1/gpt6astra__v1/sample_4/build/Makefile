CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra -Wpedantic
LDFLAGS ?=

.PHONY: all clean

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) sched.cpp -o $@ $(LDFLAGS)

clean:
	rm -f sched
