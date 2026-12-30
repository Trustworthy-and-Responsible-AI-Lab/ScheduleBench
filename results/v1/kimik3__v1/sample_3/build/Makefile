# Makefile -- builds the "sched" executable
CXX      ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) sched.cpp -o sched

clean:
	rm -f sched

.PHONY: all clean
