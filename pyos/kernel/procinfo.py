"""Proveedores de /proc (4.0.0, PyCore): el texto de cada fichero global y de /proc/<pid>/*.

Estaban en kernel/main.py; se han movido sin cambiar ni una línea de su salida. Kernel hereda
de ProcInfo, así que procfs sigue llamando a k.proc_<nombre>() como antes."""
from .errors import KError, ENOEXEC
from .interrupts import VEC_PAGE_FAULT, VEC_SYSCALL
from .fs.pyfs import BLOCK
from .mm.pmm import PAGE_SIZE
from .version import VERSION


class ProcInfo(object):
    def proc_meminfo(self):
        pmm = self.pmm
        live = [p for p in self.procs.values() if p.aspace is not None]
        user = sum(p.aspace.rss for p in live) * PAGE_SIZE
        pts = sum(p.aspace.pt_pages for p in live) * PAGE_SIZE
        rows = [("MemTotal", pmm.total_bytes), ("MemFree", pmm.free_bytes),
                ("MemUsed", pmm.total_bytes - pmm.free_bytes), ("Reserved", pmm.reserved * PAGE_SIZE),
                ("UserPages", user), ("PageTables", pts),
                ("BufferCache", len(self.bcache._c) * BLOCK), ("Dirty", self.bcache.dirty_count * BLOCK)]
        return "".join("%-14s%10d kB\n" % (k + ":", v // 1024) for k, v in rows) + \
            "%-14s%10d\n%-14s%10d\n" % ("FrameAllocs:", pmm.allocs, "FrameFrees:", pmm.frees)

    def proc_uptime(self):
        return "%.2f %.2f\n" % (self.sched.ticks / float(self.hz), self.sched.idle_ticks / float(self.hz))

    def proc_interrupts(self):
        lines = ["%4s %10s  %s" % ("VEC", "COUNT", "NAME")]
        for vec, name, count in self.intc.stats():
            lines.append("%4d %10d  %s" % (vec, count, name))
        lines.append("sondeos: %d" % self.intc.polls)
        return "\n".join(lines) + "\n"

    def proc_mounts(self):
        return "".join("%s %s %s %s 0 0\n" % (getattr(fs, "tag", fs.name), mp, fs.name,
                                              "ro" if getattr(fs, "readonly", False) else "rw")
                       for mp, fs in sorted(self.vfs.mounts.items()))

    def proc_devices(self):
        return "".join("%3d,%-3d %-8s %s\n" % (d.major, d.minor, d.name, d.description) for d in self.devices.all())

    def proc_kcfs(self):
        return self.kcfs.proc_text()

    def proc_version(self):
        import sys
        return "PyOS %s (CPython %s, %s) kernel-sha256 %s\n" % (
            VERSION, sys.version.split()[0], self.m.kind, self.bi.kernel_sha256[:16])

    def proc_cmdline(self):
        return self.bi.cmdline + "\n"

    def proc_filesystems(self):
        return "pyfs\nnodev devfs\nnodev procfs\n"

    def proc_stat(self):
        insns = sum(p.vm.icount for p in self.procs.values() if p.vm is not None)
        return ("ctxt %d\nticks %d\nprocesses %d\nsyscalls %d\npagefaults %d\n"
                "pvm_instructions %d\ncode_cache %d/%d\ncompile_ms %d\n" % (
                    self.sched.switches, self.sched.ticks, self.forks, self.idt.counts[VEC_SYSCALL],
                    self.idt.counts[VEC_PAGE_FAULT], insns, self.loader.hits, self.loader.misses,
                    self.loader.compile_ms) + self._pvmcode_stat())

    def _pvmcode_stat(self):
        pb = self.loader.prebuilt
        if pb is None:
            return "pvmcode 0/0\npvmcode_ms 0\n"
        return "pvmcode %d/%d\npvmcode_ms %d\n" % (pb.hits, pb.hits + len(pb.index), pb.decode_ms)

    def proc_cpuinfo(self):
        info = self.m.info()
        keys = ("platform", "cpu", "timer", "firmware", "kbd", "uart")
        out = "".join("%-10s: %s\n" % (k, info[k]) for k in keys if k in info)
        return out + "pvm       : CPU virtual de PyOS, ISA de pila, apropiación por instrucciones\n"

    def proc_net(self):
        return self.net.proc_text()

    def proc_gfx(self):
        return self.gfx.proc_text()

    def proc_linux(self):
        return self.linux.listing()

    def proc_latency(self):
        """Huecos entre sondeos de interrupciones (us): el máximo desde que arrancó el bucle
        del kernel y el de cada segundo reciente. Más el paso de compilación más largo."""
        lines = ["max_gap_us %d" % int(self._gap_max * 1e6),
                 self.gcpolicy.text(),
                 "compile_max_step_us %d" % int(self.compiler.max_step_s * 1e6),
                 "compile_jobs %d completed %d cancelled %d inflight_bytes %d" % (
                     len(self.compiler.jobs), self.compiler.completed, self.compiler.cancelled,
                     self.compiler.inflight)]
        slow = sorted(self._slow_sys.items(), key=lambda kv: -kv[1])[:8]
        if self.kdiag:
            lines.append("slow_syscalls " + " ".join("%s=%d" % (n, int(t * 1e6)) for n, t in slow))
        for what, (t, pid, name, n) in sorted(self.executor.slow.items()):
            lines.append("slow_%s_us %d pid %d %s insns %d" % (what, int(t * 1e6), pid, name, n))
        for sec, gap in list(self._gaps) + [(self._gap_sec, self._gap_sec_max)]:
            if sec >= 0:
                lines.append("s %d %d" % (sec, int(gap * 1e6)))
        return "\n".join(lines) + "\n"

    def proc_channels(self):
        return "".join("%-24s %6d %4d\n" % row for row in self.ipc.listing())

    def proc_pci(self):
        return "".join(line + "\n" for line in self.m.info().get("pci", [])) or "(sin bus PCI)\n"

    def proc_process_file(self, p, what):
        a = p.aspace
        if what == "status":
            rss = a.rss * 4 if a else 0
            pts = a.pt_pages * 4 if a else 0
            insns = p.vm.icount if p.vm is not None else 0
            acct = p.vm.mem if p.vm is not None else None
            cpu = p.rlimits.get("cpu")
            return ("Name:\t%s\nPid:\t%d\nPPid:\t%d\nUid:\t%d\nState:\t%s\nWChan:\t%s\nCpuTicks:\t%d\n"
                    "Instructions:\t%d\nSyscalls:\t%d\nVmRSS:\t%d kB\nVmPTE:\t%d kB\nFaults:\t%d\n"
                    "VmHeap:\t%d kB\nVmHeapPeak:\t%d kB\nMemQuota:\t%d kB\nCpuLimit:\t%s\n"
                    "Cwd:\t%s\nSignals:\t%s\nPgid:\t%d\nSid:\t%d\nNice:\t%d\nCaps:\t%s\n" % (
                        p.name, p.pid, p.ppid, p.uid, p.state, p.wait_channel or "-", p.cpu_ticks, insns,
                        p.syscalls, rss, pts, a.faults if a else 0,
                        (acct.used >> 10) if acct else 0, (acct.peak >> 10) if acct else 0,
                        (p.rlimits.get("mem") or 0) >> 10, "%d s" % cpu if cpu else "sin límite",
                        p.cwd, ",".join(str(s) for s in sorted(p.sighandlers)) or "-",
                        p.pgid, p.sid, p.nice, ",".join(sorted(p.caps)) or "-"))
        if what == "maps":
            return a.maps() if a else ""
        if what == "cmdline":
            return " ".join(p.argv) + "\n"
        if what == "fd":
            return "".join("%d %s\n" % (fd, of.path) for fd, of in sorted(p.fds.items()))
        if what == "stack":
            if p.vm is None:
                return ""
            out = []
            for f in p.vm.frames:
                pc = max(f.pc - 1, 0)
                line = f.code.lines[pc] if f.code.lines else 0
                out.append("%s:%d %s" % (f.code.filename, line, f.code.name))
            return "\n".join(reversed(out)) + "\n"
        raise KError(ENOEXEC)
