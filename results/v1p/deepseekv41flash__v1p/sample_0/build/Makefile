CXX = g++
CXXFLAGS = -std=c++17 -O2 -Wall
TARGET = sched

all: $(TARGET)

$(TARGET): sched.cpp
	$(CXX) $(CXXFLAGS) -o $(TARGET) sched.cpp

clean:
	rm -f $(TARGET)

.PHONY: all clean
