# Makefile - builds the real-time scheduler simulator executable "sched"
CXX      := g++
CXXFLAGS := -O2 -std=c++11 -Wall -Wextra

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o sched sched.cpp

clean:
	rm -f sched

.PHONY: all clean
