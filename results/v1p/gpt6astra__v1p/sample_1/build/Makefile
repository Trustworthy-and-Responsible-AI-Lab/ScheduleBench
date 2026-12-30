CC = gcc
CFLAGS ?= -O2 -std=c11 -Wall -Wextra -Wpedantic
LDFLAGS ?=

.PHONY: all clean

all: sched

sched: launcher.c scheduler_embedded.h
	$(CC) $(CFLAGS) launcher.c -o $@ $(LDFLAGS)

scheduler_embedded.h: scheduler.py
	python3 -c 'from pathlib import Path; data = Path("scheduler.py").read_bytes(); text = "static const char scheduler_source[] = {\n" + ",".join(str(b) for b in data) + ",0\n};\n"; Path("scheduler_embedded.h").write_text(text, encoding="ascii")'

clean:
	rm -f sched scheduler_embedded.h
