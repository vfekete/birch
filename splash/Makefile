# Needs gcc, libx11-dev, libxinerama-dev; assets need ImageMagick + xxd.
CC ?= gcc
CFLAGS ?= -O2 -Wall -Wextra
LDLIBS := -lX11 -lXinerama -lm

birch-splash: main.c assets.h
	$(CC) $(CFLAGS) -o $@ main.c $(LDLIBS)

assets.h: generate_assets.sh ../assets/Neon\ Geometric\ Birch\ Tree\ Book.png
	./generate_assets.sh

.PHONY: clean
clean:
	rm -f birch-splash assets.h
