"""Reference and broken solutions. usage: reference.py WORKDIR [--broken]"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

TASK = Path(__file__).resolve().parent
wd = Path(sys.argv[1])
broken = "--broken" in sys.argv
(wd / "out").mkdir(parents=True, exist_ok=True)
(wd / "inputs").mkdir(exist_ok=True)
shutil.copy2(TASK / "inputs" / "adapter_plate.stl", wd / "inputs")
src = (TASK / "truth.py").read_text(encoding="utf-8").split("def original")[0]
if broken:  # faceted bore read as 21.6 and the plate grown downwards
    src = src.replace("BORE = (6.0, 0.0, 11.0)", "BORE = (6.0, 0.0, 10.8)")
    tail = "part = Pos(0, 0, -2) * plate(6.0, True)\n"
else:
    tail = "part = plate(6.0, True)\n"
tail += ("from pathlib import Path\nfrom build123d import export_step\nout = Path(__file__).parent\n"
         "export_step(part, str(out / 'plate.step'))\nexport_stl(part, str(out / 'plate.stl'), tolerance=0.01)\n"
         "print(part.volume)\n")
(wd / "out" / "plate.py").write_text(src + tail, encoding="utf-8")
vol = float(subprocess.run([sys.executable, "out/plate.py"], cwd=wd, capture_output=True, text=True, check=True).stdout)
(wd / "out" / "result.json").write_text(json.dumps({"thickness_mm": 6, "corner_hole_diameter_mm": 4.5,
    "bore_diameter_mm": 21.6 if broken else 22.0, "bore_center_xy": [6.0, 0.0], "volume_mm3": vol}))
(wd / "out" / "README.md").write_text("Merkmale: 4 Eckbohrungen, Bohrung 22, Lochkreis, Langloch, Tasche 20x12x1.5\n")
