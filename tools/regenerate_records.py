"""Regenerate the public graph types from Core's records schema, using the pinned compiler."""
import argparse
import ast
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "src/gyldan_core/_generated"


def regenerate(schema, check):
    # Select the public messages from the authoritative schema. Other journal
    # messages are private to Core and are not Python provider dependencies.
    for name, destination in [
        ("capture-graph.v1.json", ROOT / "tests/fixtures"),
        ("mixed-parent-semantics.v1.tsv", ROOT / "src/gyldan_core/conformance/fixtures"),
    ]:
        fixture = schema.parent.parent / "fixtures" / name
        target = destination / name
        if check:
            assert target.read_bytes() == fixture.read_bytes(), target
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(fixture.read_bytes())
    license_source = schema.parent.parent / "third-party/TAUT_LICENSE"
    license_target = DEST / "TAUT_LICENSE"
    if check:
        assert license_target.read_bytes() == license_source.read_bytes(), license_target
    else:
        DEST.mkdir(parents=True, exist_ok=True)
        license_target.write_bytes(license_source.read_bytes())
    tree = ast.parse(schema.read_text(encoding="utf-8"))
    call = next(stmt.value for stmt in tree.body if isinstance(stmt, ast.Assign)
                and isinstance(stmt.targets[0], ast.Name) and stmt.targets[0].id == "SCHEMA")
    fields = [field for field in call.keywords
              if field.arg in {"CaptureGraph", "CaptureNode", "CaptureLink"}]
    assert len(fields) == 3
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        source = tmp / "capture.taut.py"
        source.write_text("from taut.ir.dsl import schema, F, INT, BIGINT, BYTES, Msg, List, Ref\n"
                          + "SCHEMA = schema(" + ", ".join(map(ast.unparse, fields)) + ")\n",
                          encoding="utf-8")
        subprocess.run(["uvx", "--from", "taut-proto==0.12.0", "tautc", "gen", str(source),
                        "--lang", "python", "--out", str(tmp), "--runtime", "source",
                        "--api-only", "--python-records", "stdlib"], check=True)
        for generated in (tmp / "python").rglob("*.py"):
            target = DEST / generated.relative_to(tmp / "python")
            body = generated.read_text(encoding="utf-8").replace(
                "from taut.", "from gyldan_core._generated.taut."
            ).replace("from taut import ", "from gyldan_core._generated.taut import ")
            # The compiler requires a single module identity for the runtime.
            # Bind that check to the same private package as the generated imports.
            if generated.name == "contracts.py":
                body = body.replace('if __name__ != "taut.contracts":',
                                    'if __name__ != "gyldan_core._generated.taut.contracts":')
            if check:
                assert target.read_text(encoding="utf-8") == body, target
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(body, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", type=Path, default=ROOT.parent / "gyldan-core/schema/records.taut.py")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    regenerate(args.schema, args.check)
