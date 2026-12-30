CXX = g++
CXXFLAGS = -O3 -Wall -Wextra -std=c++17

TARGET = sched
SRCS = sched.cpp

all: $(TARGET)

$(TARGET): $(SRCS)
	$(CXX) $(CXXFLAGS) -o $(TARGET) $(SRCS)

clean:
	rm -f $(TARGET)

.PHONY: all clean
