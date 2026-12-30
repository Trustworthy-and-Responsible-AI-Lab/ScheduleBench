CXX      := g++
CXXFLAGS := -O2 -std=c++17 -Wall -Wextra

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o $@ $<

all: sched

clean:
	rm -f sched

.PHONY: all clean
