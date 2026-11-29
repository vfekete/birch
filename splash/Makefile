# Needs gcc, libx11-dev, libxinerama-dev; assets need ImageMagick, xxd and uv.
CC ?= gcc
CFLAGS ?= -O2 -Wall -Wextra
LDLIBS := -lX11 -lXinerama -lm

birch-splash: main.c assets.h
	$(CC) $(CFLAGS) -o $@ main.c $(LDLIBS)

assets.h: generate_assets.sh logo.png
	./generate_assets.sh

logo.png: ../assets/Neon\ Geometric\ Birch\ Tree\ Book.png ../scripts/make_transparent_logo.py
	../scripts/generate_resources.sh

.PHONY: clean
clean:
	rm -f birch-splash assets.h logo.png
