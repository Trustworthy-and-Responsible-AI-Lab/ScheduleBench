CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra
CPPFLAGS ?=
LDFLAGS ?=
LDLIBS ?=

.PHONY: all clean

all: sched

sched: sched.cpp
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) sched.cpp -o $@ $(LDFLAGS) $(LDLIBS)

clean:
	rm -f sched
