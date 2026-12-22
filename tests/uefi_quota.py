"""Cuotas de la 1.0.2 en el arranque UEFI real (QEMU + OVMF, CPython 3.6.8 de edk2).

    python tests/uefi_quota.py build/uefi/pyos-uefi.img
"""
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from tests.uefi_smoke import VM, SELECTOR, HALTED  # noqa: E402

IMG = sys.argv[1] if len(sys.argv) > 1 else "build/uefi/pyos-uefi.img"
PROMPT = "root@pyos:/root# "
CMDS = [
    ("bomba", "python -c 'x = 10 ** 10 ** 8'", "OverflowError"),
    ("iter", "python -c 'x = sum(iter(int, 1))'", "OverflowError"),
    ("gen", "python -c 'x = {type(\"A\", (), {\"__hash__\": lambda s: [0 for _ in iter(int, 1)]})()}'", "Error"),
    ("memoria", "python -c 'l = [[i, i] for i in range(3000000)]'", ("exceeds its", "supera su cuota")),
    # el límite se lo pone el propio programa (ulimit -t bajaría el de la shell, que en un
    # QEMU emulado ya lleva más de 1 s de CPU: la mataría a ella, como haría bash)
    ("cpuhog1", "echo 'def main(argv):' > /bin/cpuhog.py", None),
    ("cpuhog2", "echo '    setrlimit(\"cpu\", 1)' >> /bin/cpuhog.py", None),
    ("cpuhog3", "echo '    while True:' >> /bin/cpuhog.py", None),
    ("cpuhog4", "echo '        pass' >> /bin/cpuhog.py", None),
    ("cpu", "cpuhog", ("used up its CPU limit", "agotó su límite de CPU")),
    ("httpd", "svc start httpd", "httpd"),
    ("web", "wget http://127.0.0.1/ -O /root/i.html", "HTTP 200"),
    ("vivo", "echo VIVO-UEFI", "VIVO-UEFI"),
]


def main():
    t0 = time.time()
    res = []
    with tempfile.TemporaryDirectory() as d:
        disk = os.path.join(d, "disk.img")
        shutil.copy(IMG, disk)
        vm = VM(disk, d)
        vm.expect(SELECTOR)
        vm.send_raw(b"2")
        vm.expect(PROMPT)
        print("\n=== shell tras %.0f s ===" % (time.time() - t0))
        for name, cmd, token in CMDS:
            t = time.time()
            vm.send(cmd)
            if token:
                vm.expect(token, 600)
            vm.expect(PROMPT, 600)
            res.append((name, round(time.time() - t, 1)))
            print("\n=== %s: OK en %.1f s ===" % (name, time.time() - t))
        vm.monitor("system_powerdown")
        vm.expect(HALTED, 300)
        vm.wait_exit()
    print("\nUEFI QUOTA OK", res)


if __name__ == "__main__":
    main()
