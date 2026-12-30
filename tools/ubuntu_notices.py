"""Collect redistribution notices for the official Ubuntu cross-build."""

import ast
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote

SHARE = Path("/usr/share")


def ubuntu_libraries(toc):
    """Use the actual inputs to PyInstaller, including SONAME aliases on merged /usr."""
    (entries,) = ast.literal_eval(toc.read_text(encoding="utf-8"))
    roots = ("/usr/lib/", "/lib/", "/usr/lib64/", "/lib64/")
    return {Path(source).resolve(strict=True) for _, source, kind in entries
            if kind == "BINARY" and source.startswith(roots)}


def query(*args):
    return subprocess.check_output(["dpkg-query", *args], encoding="utf-8").splitlines()


def ubuntu_notices(toc, output):
    files = ubuntu_libraries(toc)
    if not files:
        raise ValueError("Не найдены системные библиотеки в перечне PyInstaller.")
    owners = {}
    for line in query("-S", *sorted(files)):
        package, _, path = line.partition(": ")
        if Path(path) in files:
            owners[Path(path)] = package
    if missing := files.difference(owners):
        raise ValueError(f"Не определены владельцы файлов {sorted(missing)}")
    labels = sorted(set(owners.values()))
    info = {}
    for line in query("-W", "-f=${binary:Package}\\t${source:Package}\\t${source:Version}\\n", *labels):
        label, name, version = line.split("\t")
        info[label] = name, version

    output.mkdir(parents=True, exist_ok=False)
    rows = ["library\tpackage\tsource\tversion\turl\tnotice"]
    for file, label in sorted(owners.items()):
        source, version = info[label]
        url = f"https://launchpad.net/ubuntu/+source/{source}/{quote(version, safe=':+~')}"
        notice = SHARE / "doc" / label.split(":")[0] / "copyright"
        dest = output / (notice.parent.name + ".txt")
        if not dest.exists():
            shutil.copyfile(notice, dest)
        rows.append(f"{file.name}\t{label}\t{source}\t{version}\t{url}\t{dest.name}")
    (output / "sources.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    common = output / "common-licenses"
    common.mkdir()
    for path in sorted((SHARE / "common-licenses").iterdir()):
        if path.is_file() and not path.is_symlink():
            shutil.copyfile(path, common / path.name)
    print(f"Ubuntu · библиотек {len(files)} · пакетов {len(labels)}", flush=True)
