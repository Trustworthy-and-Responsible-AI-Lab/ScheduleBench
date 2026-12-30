CXX = g++
CXXFLAGS = -std=c++17 -Wall -Wextra -O3

TARGET = sched
SRCS = main.cpp

all: $(TARGET)

$(TARGET): $(SRCS)
	$(CXX) $(CXXFLAGS) -o $(TARGET) $(SRCS)

clean:
	rm -f $(TARGET)

.PHONY: all clean
