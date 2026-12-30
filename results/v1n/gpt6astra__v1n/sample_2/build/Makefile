CXX := g++
CXXFLAGS := -std=c++17 -O2 -Wall -Wextra

.PHONY: all clean

all: sched

sched: main.cpp
	$(CXX) $(CXXFLAGS) main.cpp -o sched

clean:
	rm -f sched
