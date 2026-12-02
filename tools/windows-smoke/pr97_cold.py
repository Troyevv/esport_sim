"""Review-only probe. All conversion takes place inside the running BAT/EXE server."""
import gzip
import hashlib
import json
import struct
import sys
import time
from pathlib import Path
from urllib.request import urlopen

origin, launcher, profile, *maps = sys.argv[1:]
for name in maps:
    folder = Path(profile) / "EsportSim/maps/26879581/tactical/26879581/v1" / name
    assert not folder.exists(), ("expected a cold cache", folder)
    url = f"{origin}/api/maps/{name}/tactical/26879581/v1"
    start = time.monotonic()
    with urlopen(url + "/normal.mesh.gz", timeout=60) as response:
        assert response.status == 202, response.status
    for lod in ("normal", "mobile"):
        while time.monotonic() - start < 480:
            with urlopen(f"{url}/{lod}.mesh.gz", timeout=60) as response:
                if response.status == 200:
                    blob = response.read()
                    break
                assert response.status == 202
            time.sleep(1)
        else:
            raise TimeoutError(name)
        digest = hashlib.sha256(blob).hexdigest()
        assert digest == json.loads((folder / "sha256.json").read_bytes())[lod]
        data = gzip.decompress(blob)
        (length,) = struct.unpack_from("<I", data)
        header = json.loads(data[4:4+length])
        assert (header["map"], header["lod"], header["build"], header["format"]) == (name, lod, 26879581, 1)
        with urlopen(f"{url}/{lod}.mesh.gz", timeout=60) as warm:
            assert warm.status == 200 and hashlib.sha256(warm.read()).hexdigest() == digest
        print(f"PR97-COLD {launcher} {name} {lod} {len(blob)} {digest} {time.monotonic()-start:.2f}s", flush=True)
