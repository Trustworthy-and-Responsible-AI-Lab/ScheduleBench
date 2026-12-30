CXX      := g++
CXXFLAGS := -std=c++11 -O2 -Wall

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o sched sched.cpp

clean:
	rm -f sched

.PHONY: all clean
