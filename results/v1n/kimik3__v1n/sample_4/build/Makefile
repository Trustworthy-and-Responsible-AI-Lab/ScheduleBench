# Builds the scheduling simulator as ./sched
CXX      ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra

all: sched

sched: main.cpp
	$(CXX) $(CXXFLAGS) -o $@ main.cpp

clean:
	rm -f sched

.PHONY: all clean
