"""Exercise the JSON examples from the published skill using only Python 3."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "diorama"
SCRIPTS = SKILL / "scripts"


def examples(stem):
    md = (SKILL / "references" / (stem + ".md")).read_text(encoding="utf-8")
    return [json.loads(block) for block in re.findall(r"```json\n(.*?)\n```", md, re.S)]


class Diorama(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)

    def invoke(self, name, *objects, success=True):
        files = []
        for i, data in enumerate(objects):
            path = self.work / f"点位 {i}.json"
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            files.append(path)
        result = subprocess.run([sys.executable, "-B", SCRIPTS / name, *files],
                                cwd=self.work, capture_output=True, encoding="utf-8")
        if not success:
            self.assertNotEqual(result.returncode, 0)
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_second_view_reveals_sill(self):
        result = self.invoke("measure.py", *examples("measure"))
        sill = result["planes"]["front"]["points"]["窗台右端"]
        self.assertEqual(sill["hidden"], ["A.jpg"])
        self.assertEqual(sill["xz_m"], sill["by_photo_m"]["B.jpg"])

    def test_gap_preserves_observations(self):
        marks, row = examples("bays")
        measured = self.invoke("measure.py", marks)
        fit = self.invoke("bays.py", measured, row)
        self.assertEqual(fit["points"]["C"]["xz_m"], [5, 1.2])
        self.assertEqual(fit["points"]["C"]["status"], "inferred")
        self.assertEqual(fit["points"]["A"]["status"], "observed")
        self.assertEqual(fit["scale"], "estimated")

    def test_rejects_inconsistent_spacing(self):
        marks, row = examples("bays")
        marks["planes"]["front"]["views"][0]["points"]["B"][0] += 30
        measured = self.invoke("measure.py", marks)
        self.invoke("bays.py", measured, row, success=False)

    def test_rejects_singular_plane(self):
        marks, _ = examples("bays")
        marks["planes"]["front"]["views"][0]["quad"] = [[1, 1]] * 4
        self.invoke("measure.py", marks, success=False)

    def test_preserves_existing_build(self):
        saved = self.work / "model.glb"
        saved.write_bytes(b"keep")
        result = subprocess.run([sys.executable, "-B", SCRIPTS / "build.py",
                                 ROOT / "examples/kiosk.sculta", self.work],
                                cwd=self.work, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(saved.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
