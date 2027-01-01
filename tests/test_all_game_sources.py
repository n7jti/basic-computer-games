import glob
import json
import os
import unittest
from pathlib import Path

from interpreter.basic import BasicRuntime


REPOSITORY_ROOT = os.path.dirname(os.path.dirname(__file__))
NON_RUNNABLE_LISTINGS = {
    "checkers.annotated.bas",
    "king_variable_update.bas",
}
KNOWN_LOCAL_VARIANTS = {
    os.path.join("games", "110-mastermind", "source", "mastermind.bas"),
}


class AllGameSourcesTests(unittest.TestCase):
    def test_all_runnable_listings_load_and_start(self):
        pattern = os.path.join(
            REPOSITORY_ROOT, "games", "*", "source", "*.bas"
        )
        paths = sorted(
            path for path in glob.glob(pattern)
            if not path.endswith(".upstream.bas")
            and os.path.basename(path) not in NON_RUNNABLE_LISTINGS
        )
        self.assertEqual(len(paths), 102)

        game_dirs = sorted(
            path for path in glob.glob(
                os.path.join(REPOSITORY_ROOT, "games", "*")
            )
            if os.path.isdir(path)
        )
        self.assertEqual(len(game_dirs), 96)
        metadata = Path(REPOSITORY_ROOT, "scans", "metadata", "programs.json")
        programs = [
            entry
            for entry in json.loads(metadata.read_text(encoding="utf-8"))["entries"]
            if entry["type"] == "program"
        ]
        titles = {
            f'{int(entry["printed_page"]):03d}-{entry["id"]}': entry["title"]
            for entry in programs
        }
        self.assertEqual(
            [os.path.basename(path) for path in game_dirs],
            list(titles),
        )
        for game_dir in game_dirs:
            with self.subTest(game=os.path.basename(game_dir)):
                self.assertTrue(os.path.isfile(os.path.join(game_dir, "README.md")))
                self.assertTrue(os.path.isfile(
                    os.path.join(game_dir, "source-comparison.md")
                ))
                title = titles[os.path.basename(game_dir)]
                self.assertTrue(os.path.isfile(
                    os.path.join(game_dir, "scan", title + ".pdf")
                ))
                self.assertTrue(os.path.isfile(
                    os.path.join(game_dir, "tests", "README.md")
                ))

        for path in paths:
            with self.subTest(source=os.path.relpath(path, REPOSITORY_ROOT)):
                output = []
                runtime = BasicRuntime(output.append, lambda prompt: "1")
                runtime.rng.seed(1)
                with open(path, encoding="utf-8") as source:
                    runtime.load(source.read())
                runtime.run(max_steps=1)
                self.assertTrue(runtime.stopped or runtime.paused)
                upstream = path.replace(".bas", ".upstream.bas")
                self.assertTrue(os.path.isfile(upstream))
                relative_path = os.path.relpath(path, REPOSITORY_ROOT)
                if relative_path not in KNOWN_LOCAL_VARIANTS:
                    self.assertEqual(
                        Path(path).read_bytes(), Path(upstream).read_bytes()
                    )


if __name__ == "__main__":
    unittest.main()
