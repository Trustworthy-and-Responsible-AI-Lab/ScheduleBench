CXX = g++
CXXFLAGS = -O3 -Wall -Wextra -std=c++17
TARGET = sched

all: $(TARGET)

$(TARGET): main.cpp
	$(CXX) $(CXXFLAGS) -o $(TARGET) main.cpp

clean:
	rm -f $(TARGET)

.PHONY: all clean
