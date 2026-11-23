"""Optional test-only overlay for a read-only RoboCasa installation.

The installed source/assets are never modified. Only transient object XML moves
out of the asset tree; relative mesh/texture references keep their original target.
"""

import argparse
import importlib.util
from pathlib import Path
import shutil


def prepare(destination):
    spec = importlib.util.find_spec("robocasa")
    if spec is None:
        raise RuntimeError("Run with the simulation Python that has RoboCasa installed")
    source = Path(spec.origin).parent.resolve()
    root = Path(destination).resolve()
    target = root / "robocasa"
    if target == source or source in target.parents:
        raise ValueError("Overlay must be outside the installed RoboCasa package")
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("assets", "__pycache__"), dirs_exist_ok=True)
    assets = target / "models/assets"
    if not assets.exists():
        assets.symlink_to(source / "models/assets", target_is_directory=True)
    path = target / "models/objects/objects.py"
    text = path.read_text()
    marker = '        # write modified xml (and make sure to postprocess any paths just in case)'
    old_path = 'new_xml_path = os.path.join(folder, "{}_{}.xml".format(time_str, os.getpid()))'
    if text.count(marker) != 1 or text.count(old_path) != 1:
        raise RuntimeError("RoboCasa temporary XML implementation changed; inspect it before adapting the overlay")
    text = text.replace(marker, '''        # Resolve against the original object folder before relocating temporary XML.
        for element in root.findall("asset/*"):
            filename = element.get("file")
            if filename and not os.path.isabs(filename):
                element.set("file", os.path.join(folder, filename))
''' + marker)
    text = text.replace(old_path, 'new_xml_path = os.path.join(__import__("tempfile").gettempdir(), "franka365_{}_{}.xml".format(time_str, os.getpid()))')
    path.write_text(text)
    print(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    prepare(parser.parse_args().destination)
