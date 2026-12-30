# Makefile -- builds the real-time scheduler simulator.
# 'make' produces the executable named 'sched'.

CXX      := g++
CXXFLAGS := -O2 -std=c++17 -Wall -Wextra

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o sched sched.cpp

clean:
	rm -f sched

.PHONY: clean
