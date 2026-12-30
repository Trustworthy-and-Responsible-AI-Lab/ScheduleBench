CXX ?= g++
CPPFLAGS ?=
CXXFLAGS ?= -O2 -Wall -Wextra
LDFLAGS ?=
LDLIBS ?=

.PHONY: all clean

all: sched

sched: sched.cpp
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) -std=c++17 sched.cpp $(LDFLAGS) $(LDLIBS) -o $@

clean:
	rm -f sched
