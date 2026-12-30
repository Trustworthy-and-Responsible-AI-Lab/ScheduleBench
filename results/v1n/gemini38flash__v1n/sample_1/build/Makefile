CXX = g++
CXXFLAGS = -Wall -Wextra -O2 -std=c++17

TARGET = sched

all: $(TARGET)

$(TARGET): sched.cpp
	$(CXX) $(CXXFLAGS) -o $(TARGET) sched.cpp

clean:
	rm -f $(TARGET)

.PHONY: all clean
