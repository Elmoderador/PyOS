"""diag: diagnóstico del sistema, y fsck en un sistema montado (syscall 89)."""
import time

from pyos.hal.emulated import FileDisk
from pyos.kernel.fs.buffercache import BufferCache
from pyos.kernel.fs.pyfs import BLOCK, PyFS
from pyos.kernel.fs.vfs import O_CREAT, O_RDWR, OpenFile

from tests.secbench import _image
from tests.sysfuzz import add_files
from tests.test_sec import boot
from pyos.hal.emulated import elevated  # noqa: E402


def test_fsck_no_cuenta_como_error_un_fichero_borrado_pero_abierto(tmp_path):
    p = tmp_path / "f.img"
    p.write_bytes(bytes(256 * BLOCK))
    d = FileDisk(str(p))
    PyFS.format(BufferCache(d, 0, BLOCK, 256), time.time)
    fs = PyFS(BufferCache(d, 0, BLOCK, 256), time.time)
    of = OpenFile(fs.open(["tmp"], O_RDWR | O_CREAT), O_RDWR, "/tmp")
    of.write(b"x" * 10000)
    fs.unlink(["tmp"])                   # sigue abierto: huérfano
    assert fs.orphans and fs.fsck(repair=False)["errors"] == 0
    of.close()
    assert not fs.orphans and fs.fsck(repair=False)["errors"] == 0
    d.close()


ROMPE = b'''
def main(argv):
    pid = fork()
    if pid == 0:
        exit(0)
    waitpid(pid)
'''


def test_diag_en_el_sistema():
    img = _image()
    add_files(img, {"/bin/rompe.py": ROMPE,
                    "/etc/svc/malo.svc": b"name: malo\nexec: /bin/false.py\ndescription: x\n"})
    out = boot(img, ["diag", "segv", *elevated("svc start malo"), "sleep 0.5", "diag -o /root/informe.txt",
                     "cat /root/informe.txt", "halt"], timeout=120)
    first = out.split("# diag\n", 1)[1].split("prueba@pyos:", 1)[0]
    assert "fsck: sin errores" in first and "logd" in first and "svc" in first
    assert "SIN PROBLEMAS" in first
    rep = out.split("# cat /root/informe.txt", 1)[1].split("prueba@pyos:", 1)[0]
    assert "diag: informe en /root/informe.txt" in out
    assert "malo       fallido" in rep and "segfault" in rep
    assert "PROBLEMAS: servicio malo fallido" in rep
    assert "Traceback" not in out
