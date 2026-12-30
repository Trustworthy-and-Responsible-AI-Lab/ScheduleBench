CXX      ?= g++
CXXFLAGS ?= -O2 -std=c++11 -Wall

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o sched sched.cpp

clean:
	rm -f sched

.PHONY: all clean
