CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra
CPPFLAGS ?= -Iinclude -Isrc

SRC := $(wildcard src/*.cpp)
BIN := bin/srbench

.PHONY: all clean test
all: $(BIN)

$(BIN): $(SRC) tools/srbench.cpp include/raster.h docs/SPEC.md
	@mkdir -p bin
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) -o $(BIN) $(SRC) tools/srbench.cpp

test: $(BIN)
	python3 tests/check_public.py

clean:
	rm -rf bin
