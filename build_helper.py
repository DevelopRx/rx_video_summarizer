"""Two jobs for build_exe.bat, which runs this file (you don't need to):

python build_helper.py version <file>      writes the version details Windows shows for the .exe
python build_helper.py license <folder>    writes the LICENSE that goes with the .exe in folder: the program's own,
                                           then those of everything built into the .exe"""
import re
import sys
import sysconfig
from importlib import metadata
from pathlib import Path

from rxvideo import VERSION

ROOT = Path(__file__).resolve().parent
COMPANY = "DevelopRx"
PROGRAM = "Rx Video Summarizer"
LICENSE_NAME = re.compile(r"(licen[sc]e|copying|notice)", re.I)


def version_details():
    """The text PyInstaller's --version-file reads (Properties > Details in Windows)."""
    numbers = ([int(n) for n in re.findall(r"\d+", VERSION)] + [0, 0, 0, 0])[:4]
    found = re.search(r"^Copyright .+$", (ROOT / "LICENSE").read_text(encoding="utf-8"), re.M)
    details = {"CompanyName": COMPANY, "ProductName": PROGRAM, "FileDescription": PROGRAM,
               "FileVersion": VERSION, "ProductVersion": VERSION, "InternalName": PROGRAM,
               "OriginalFilename": f"{PROGRAM}.exe", "LegalCopyright": found.group(0).strip() if found else COMPANY}
    strings = ", ".join(f"StringStruct({key!r}, {value!r})" for key, value in details.items())
    return (f"VSVersionInfo(ffi=FixedFileInfo(filevers={tuple(numbers)}, prodvers={tuple(numbers)}), kids=["
            f"StringFileInfo([StringTable('040904B0', [{strings}])]), "
            "VarFileInfo([VarStruct('Translation', [1033, 1200])])])\n")


def bundled_packages(folder):
    """The installed packages that PyInstaller put into the .exe in folder."""
    from PyInstaller.archive.readers import CArchiveReader
    archive = CArchiveReader(str(folder / f"{PROGRAM}.exe"))
    names = {name.split(".")[0] for name in archive.open_embedded_archive("PYZ.pyz").toc}
    names |= {re.split(r"[\\/.]", name)[0] for name in archive.toc}
    owners = metadata.packages_distributions()
    return sorted({package for name in names for package in owners.get(name, ())}, key=str.lower)


def other_licenses(folder):
    """[(name, license text)] for the work of others inside the .exe. The text is empty for a
    package that came without a license file."""
    assets = ROOT / "rxvideo" / "assets"
    found = [("QuickJS-ng", [assets / "LICENSE-quickjs.txt"]), ("Open Sans (font)", [assets / "OFL.txt"]),
             # Python's own license also covers what comes with it: OpenSSL, Tcl/Tk and others
             ("Python", [Path(sysconfig.get_config_var("installed_base")) / "LICENSE.txt"])]
    for package in bundled_packages(folder):
        found.append((package, [f.locate() for f in metadata.files(package) or ()
                                if f.parts[0].endswith(".dist-info") and LICENSE_NAME.search(f.name)
                                and f.locate().is_file()]))
    return [(name, "\n\n".join(f.read_text(encoding="utf-8", errors="replace").strip() for f in files))
            for name, files in found]


def combined_license(others):
    """The LICENSE next to the .exe: this program's own license first, then the others'."""
    line = "=" * 78
    parts = [(ROOT / "LICENSE").read_text(encoding="utf-8").strip(),
             f"{line}\nOTHER PEOPLE'S WORK IN THIS PROGRAM\n\n"
             f"The license above covers {PROGRAM} itself. The .exe also contains the\n"
             "work of others, each under its own license below:\n\n"
             + "\n".join(f"  {name}" for name, text in others if text)]
    parts += [f"{line}\n{name}\n{line}\n\n{text}" for name, text in others if text]
    return "\n\n\n".join(parts) + "\n"


if __name__ == "__main__":
    job, where = sys.argv[1], Path(sys.argv[2])
    if job == "version":
        where.write_text(version_details(), encoding="utf-8")
    elif job == "license":
        licenses = other_licenses(where)
        (where / "LICENSE").write_text(combined_license(licenses), encoding="utf-8")
        for name in (name for name, text in licenses if not text):
            print(f"Note: {name} has no license file to include.")
    else:
        sys.exit(f"Unknown job: {job}")
