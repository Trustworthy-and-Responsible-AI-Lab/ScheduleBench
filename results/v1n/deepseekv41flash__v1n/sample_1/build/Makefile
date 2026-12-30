CXX = g++
CXXFLAGS = -O2 -std=c++17 -Wall

TARGET = sched
SRC = sched.cpp

all: $(TARGET)

$(TARGET): $(SRC)
	$(CXX) $(CXXFLAGS) -o $(TARGET) $(SRC)

clean:
	rm -f $(TARGET)

.PHONY: all clean
