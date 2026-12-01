FROM debian:13-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0
RUN apt-get update && apt-get install -y --no-install-recommends kicad=9.0.2+dfsg-1 kicad-symbols kicad-footprints prusa-slicer=2.9.2+dfsg-1 xvfb xauth python3 && rm -rf /var/lib/apt/lists/*
