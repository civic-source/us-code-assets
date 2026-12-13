"""Independent restore check. Never extract paths from the archive to disk."""
from hashlib import sha256
from pathlib import Path, PurePosixPath
import io
import json
import tarfile
import zipfile

ARCHIVE_CAP = 16 * 1024 * 1024
PREFIX = "/us-code-tracker/"
BASE = Path(__file__).resolve().parent.parent
SCOPE = "e6772097a67d0a49fbc3c1b58c16c4b76e56df1a15dd90708c48e55bc060d953"
V3_ZIP = "9edd50ca6aa200052b3aa7685b9e063a9351cf3be875ef42e63aceed60dac8cb"
PAGES = {
    "statute/title-2/chapter-25/section-1511/index.html":"2d24c32c54a4f5f64571b57988536cb34e9c9861b855799c1e9967dc00fa105a",
    "statute/title-2/chapter-25/section-1532/index.html":"390b6fd42581b77fc5962b95a4050b910ef3106c35d25d3bfccb5be4e05709bd",
    "statute/title-2/chapter-17a/section-658/index.html":"7e220aedc46b47ae93071c7e66ae31c1e89273d5625bca85957e125805b5fe58",
}


def digest(data):
    return sha256(data).hexdigest()


def read_checkpoint(path, expected_zip):
    raw=path.read_bytes()
    assert len(raw)<ARCHIVE_CAP and digest(raw)==expected_zip
    with zipfile.ZipFile(io.BytesIO(raw)) as outer:
        assert set(outer.namelist())=={"checkpoint.tgz","verification.json"} and len(outer.namelist())==2
        assert outer.getinfo("checkpoint.tgz").file_size<ARCHIVE_CAP
        assert outer.getinfo("verification.json").file_size<8192
        archive=outer.read("checkpoint.tgz")
        report=json.loads(outer.read("verification.json"))
    assert digest(archive)==report["package"] and len(archive)==report["bytes"]
    assert report["edition"]=="pl-119-154" and report["status"]=="private-candidate"
    assert report["identical_second_pack"] is True and report["scope"]==SCOPE
    assert report["pins"]==digest((BASE/"pins.json").read_bytes())
    data={}
    unpacked=0
    with tarfile.open(fileobj=io.BytesIO(archive),mode="r|gz") as inner:
        for index,item in enumerate(inner):
            assert index<10000 and item.isfile() and item.name not in data
            p=PurePosixPath(item.name)
            assert str(p)==item.name and not p.is_absolute() and ".." not in p.parts
            unpacked+=item.size
            assert 0<=item.size<=ARCHIVE_CAP and unpacked<32*ARCHIVE_CAP
            data[item.name]=inner.extractfile(item).read()
    assert list(data)==sorted(data)
    inventory=json.loads(data["manifest.json"])
    assert digest(data["manifest.json"])==report["manifest"]
    assert set(data)-{"manifest.json"}==set(inventory)
    for name, b in data.items():
        if name!="manifest.json":
            assert inventory[name]==[len(b),digest(b)],name
    return data,report

