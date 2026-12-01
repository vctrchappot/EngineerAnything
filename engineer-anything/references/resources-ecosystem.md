# Curated Resources, Libraries, APIs & Producers Ecosystem

Do not hardcode guesses for COTS hardware dimensions, component footprints, PBR textures, or fabricator limits. Query the machine-readable catalogs bundled with **EngineerAnything** on demand:

```bash
# 1. Discover tools, official download URLs & package-manager install commands
python3 scripts/engineer.py discover --capability cad
python3 scripts/engineer.py discover --capability gltf

# 2. Query COTS 3D STEP libraries, EDA symbol/footprint repos, PBR/HDRI packs & handbooks
python3 scripts/engineer.py resources --category cots-cad
python3 scripts/engineer.py resources --category eda-libraries
python3 scripts/engineer.py resources --category cgi-assets
python3 scripts/engineer.py resources --search noctua

# 3. Query manufacturing producers, PCB/CNC/3D-print bureaus & component distributors
python3 scripts/engineer.py producers --process pcb
python3 scripts/engineer.py producers --process carbon-fiber
python3 scripts/engineer.py producers --region EU
python3 scripts/engineer.py producers --api-only
```

## Catalog files

- [`assets/tools.json`](../assets/tools.json) — 77 tools, CLIs, libraries, MCP servers, official download portals, package-manager install commands, verification fixtures, and runtime verification status.
- [`assets/resources.json`](../assets/resources.json) — 22 curated COTS STEP databases (McMaster-Carr, MISUMI, GrabCAD, TraceParts, Noctua, Raspberry Pi, Adafruit), EDA libraries (KiCad 3D, SnapMagic, Ultra Librarian, `easyeda2kicad`, Octopart/Nexar), CC0 CGI/PBR/HDRI/game kits (Poly Haven, ambientCG, Kenney, Quaternius, Khronos glTF, Hunyuan3D/TRELLIS), and handbooks (Parker O-Ring, ISO 2768, Ruthex/CNC Kitchen, MatWeb).
- [`assets/producers.json`](../assets/producers.json) — 15 verified fabrication houses & component suppliers (JLCPCB, PCBWay, Eurocircuits, AISLER, OSH Park, SendCutSend, JLC3DP/JLCNC, Xometry, Fractory, Craftcloud, CNCmadness/Armattan Carbon, DigiKey, Mouser, LCSC, Accu) with accepted formats, regions, typical capabilities, MOQs, and API links.

## Authorization & verification rule

Always verify critical dimensions from community COTS models against primary datasheets, verify live vendor stock/pricing before prototyping, and require **explicit user authorization** before uploading private designs or submitting orders to any external producer.
