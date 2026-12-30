# Real-Time Scheduler Simulator
CXX      := g++
CXXFLAGS := -std=c++17 -O2 -Wall -Wextra
TARGET   := sched
SRC      := sched.cpp

all: $(TARGET)

$(TARGET): $(SRC)
	$(CXX) $(CXXFLAGS) -o $(TARGET) $(SRC)

clean:
	rm -f $(TARGET)

.PHONY: all clean
