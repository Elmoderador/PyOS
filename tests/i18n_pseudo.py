import json, tempfile, shutil, sys
from pathlib import Path
from pyos.tools import i18n, mkimage
from tests.test_term import boot
tmp = Path(tempfile.mkdtemp())
src = tmp / "locale"
doms = i18n.extract_all()
for d in ("sistema", "look"):
    (src / "it").mkdir(parents=True, exist_ok=True)
    cat = {k: "«" + k + "»" for k in doms[d]}
    (src / "it" / (d + ".json")).write_text(json.dumps(cat, ensure_ascii=False))
i18n.LOCALE_SRC = src
img = str(tmp / "p.img")
mkimage.build(img, size_mb=8)
rc, out = boot(img, sys.argv[1:] + ["halt"], timeout=60)
print(out[-6000:])
