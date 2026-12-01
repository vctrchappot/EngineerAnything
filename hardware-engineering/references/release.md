# Evidence and releases

Use one record per requirement and one gate per applicable engineering concern. Record command, tool/version, inputs, measured result, tolerance, and dated evidence. Record who signed off on a deviation and its scope. Waivers retain the original failing or missing evidence. An unverified critical requirement blocks the corresponding release claim.

| Gate | Minimum basis for a pass |
| --- | --- |
| Requirements | Measurable limits, agreed operating conditions and traceable critical inputs |
| Architecture | Interface contracts and calculations against the envelope, loads, power and budget |
| Geometry and dimensions | Native validity, export round-trip, measurements and reviewed views |
| Assembly | Collision, tolerance, insertion and service-access checks |
| Materials and manufacturing | Datasheet/process compatibility and manufacturing-profile review |
| FDM / resin | Native slice and inspected layers, process constraints, physical coupon or validation plan |
| Electrical, power and signal integrity | Pin map, ERC/DRC, connectivity, calculations, layout review and applicable simulation or tests |
| Firmware | Locked clean build, tests, binary hashes and explicit hardware test coverage |
| Stock and costs | Exact order quantities including minimum lots, evidence timestamps and landed spend |
| Reproducibility | Clean rebuild, pinned inputs and equivalent exports |
| Physical verification | Actual inspection measurements, conditions, samples and test observations |

Use `draft`, `digital`, `prototype`, `physical` or `production` release states. A digital result can leave factory checks, procurement and physical validation pending. Prototype requires confirmed manufacturing and procurement basis and a physical test plan. Physical adds completed physical tests. Production requires all of those plus a documented production qualification. Mark irrelevant gates `na` with a reason.

Include editable source, neutral geometry, drawings, manufacturing outputs, BOM, assembly and physical test plan as applicable. Preserve source and dependencies under version control. Use `engineering.py manifest PROJECT --output PROJECT/manifest.json` on a curated release directory and `engineering.py verify PROJECT PROJECT/manifest.json` to check it. The structural validator checks status and evidence references. Review technical content separately. Compare normalized engineering properties across builds when exporters embed timestamps or randomized IDs.

For changes, record the affected requirements and interfaces, rerun downstream gates and promote a new revision with one immutable manifest. Archive material, firmware and manufacturing revisions together.
