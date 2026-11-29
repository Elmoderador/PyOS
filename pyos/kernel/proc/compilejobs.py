"""Compilación por pasos en el kernel (2.0).

Compilar no se puede expropiar desde fuera, así que el compilador es un generador de pasos
acotados (cpu/compiler.compile_incremental, con el análisis por trozos de cpu/chunkparse) y
este módulo lo reparte: cada vez que el proceso tiene la CPU, la syscall avanza su trabajo
durante STEP_BUDGET_S y, si no ha terminado, lanza Yield (sigue pendiente; el proceso vuelve
a la cola de listos y el kernel atiende antes a las interrupciones y a los demás).

Garantías:
- Resultado: el mismo Code que compilar de una vez (lo comprueban los tests byte a byte).
- Sin estados a medias: el trabajo es privado del proceso; solo al terminar se publica en la
  caché del cargador. Si falla, se cancela o el proceso muere, no queda nada.
- Cancelación: una señal pendiente cancela el trabajo y la syscall devuelve EINTR (como las
  demás syscalls que esperan); la muerte del proceso lo libera (release_hooks).
- Memoria del kernel: lo que se compila a la vez está acotado (INFLIGHT_MAX bytes de fuente;
  el árbol que generan vive en el kernel). Quien no cabe espera en una cola.
- CPU: el tiempo de compilación se cobra al proceso (ticks) y cuenta para setrlimit("cpu").
"""
import hashlib

from ..cpu.chunkparse import TooBig
from ..cpu.compiler import CompileError, compile_incremental, compile_steps
from ..errors import KError, EFBIG, EINTR, ENOEXEC
from .process import Block, WaitQueue, Yield

STEP_BUDGET_S = 0.010        # trabajo de compilación por turno del proceso
INFLIGHT_MAX = 512 * 1024    # bytes de fuente compilándose a la vez en todo el sistema


class _Job(object):
    __slots__ = ("key", "gen", "size", "src", "lkey", "arg", "steps")

    def __init__(self, key, gen, size, src=None, lkey=None, arg=None):
        self.key, self.gen, self.size, self.src, self.lkey = key, gen, size, src, lkey
        self.arg = arg if arg is not None else src     # el objeto que llega en cada reintento
        self.steps = 0


class CompileJobs(object):
    def __init__(self, kernel, loader, clock):
        self.k = kernel
        self.loader = loader
        self.clock = clock
        self.jobs = {}                      # pid -> _Job
        self.inflight = 0
        self.wq = WaitQueue(kernel, "compilar")
        self.max_step_s = 0.0               # paso más largo observado (diagnóstico)
        self.completed = self.cancelled = 0

    # ------------------------------------------------------------------ ciclo de vida
    def _admit(self, p, size):
        if self.inflight and self.inflight + size > INFLIGHT_MAX:
            if p.pending_signals:
                raise KError(EINTR)
            raise Block(self.wq)

    def _finish(self, pid):
        job = self.jobs.pop(pid, None)
        if job is not None:
            self.inflight -= job.size
            job.gen.close()
            self.wq.wake_all()
        return job

    def cancel(self, pid):
        if self._finish(pid) is not None:
            self.cancelled += 1

    release = cancel                         # release_hook(pid) al morir el proceso

    def _start(self, p, key, gen, size, src=None, lkey=None, arg=None):
        old = self.jobs.get(p.pid)
        if old is not None:
            if old.key == key:
                return old
            self.cancel(p.pid)               # otra compilación distinta: la anterior sobra
        self._admit(p, size)
        job = self.jobs[p.pid] = _Job(key, gen(), size, src, lkey, arg)
        self.inflight += size
        return job

    def resume(self, p, src):
        """El trabajo en curso de `p` si es sobre este mismo objeto fuente (el reintento de la
        misma syscall recibe el mismo objeto): evita revalidarlo, codificarlo y resumirlo en
        cada turno, que con fuentes grandes costaba tanto como compilar."""
        job = self.jobs.get(p.pid)
        return job if job is not None and job.arg is src else None

    def _run(self, p, job):
        """Avanza el trabajo un turno. Devuelve el resultado, lanza el error del compilador
        o Yield si queda trabajo."""
        if p.pending_signals:
            self.cancel(p.pid)
            raise KError(EINTR)
        clock = self.clock
        t0 = clock()                         # un solo acceso al reloj por paso
        t_end = t0 + STEP_BUDGET_S
        gen = job.gen
        while True:
            try:
                next(gen)
            except StopIteration as e:
                self._account(clock() - t0)
                self._finish(p.pid)
                self.completed += 1
                return e.value
            except BaseException:
                self._account(clock() - t0)
                self._finish(p.pid)
                raise
            t1 = clock()
            self._account(t1 - t0)
            t0 = t1
            job.steps += 1
            if t1 >= t_end:
                raise Yield()

    def _account(self, dt):
        if dt > self.max_step_s:
            self.max_step_s = dt
        self.loader.compile_ms += dt * 1000.0

    # ------------------------------------------------------------------ usos
    def job_of(self, p, key):
        job = self.jobs.get(p.pid)
        return job if job is not None and job.key == key else None

    def compile_cached(self, p, source, path, key=None, arg=None):
        """Code de `source` (bytes) con la caché del cargador (include, exec, spawn). Falla
        como Loader.load: KError(ENOEXEC) si no compila o no es UTF-8, KError(EFBIG) si es
        demasiado grande; además EINTR (señal) o Yield/Block (sigue en curso)."""
        try:
            return self._compile_cached(p, source, path, key, arg)
        except UnicodeDecodeError as e:
            raise KError(ENOEXEC, "%s: %s" % (path, e))
        except CompileError as e:
            raise KError(ENOEXEC, str(e))
        except TooBig as e:
            raise KError(EFBIG, "%s: %s" % (path, e))

    def _compile_cached(self, p, source, path, key, arg):
        job = self.resume(p, arg if arg is not None else source)
        if job is None:
            self.loader.check_size(source, path)
            lkey = hashlib.sha256(source).hexdigest()
            hit = self.loader.lookup(lkey)
            if hit is not None:
                return hit
            text = source.decode("utf-8")
            job = self._start(p, key or ("file", path, lkey),
                              lambda: compile_incremental(text, path), len(source), source, lkey,
                              arg)
        code = self._run(p, job)
        self.loader.store(job.lkey, code)
        return code

    def compile_repl(self, p, source, filename):
        """pycompile de texto que no es un fichero: (Code, es_expresión). Mismas reglas que
        antes: si el texto es una sola expresión se compila `_ = (texto)`.
        SyntaxError del primer análisis (formato del REPL) o CompileError del segundo."""
        job = self.resume(p, source)
        if job is None:
            key = ("repl", filename, id(source))
            job = self._start(p, key, lambda: _repl_steps(source, filename), len(source), source)
        return self._run(p, job)


def _repl_steps(source, filename):
    from ..cpu.chunkparse import gparse
    tree = yield from gparse(source, filename)          # SyntaxError tal cual (formato REPL)
    yield
    if len(tree.body) == 1 and type(tree.body[0]).__name__ == "Expr":
        src2 = "_ = (" + source.strip() + "\n)\n"
        code = yield from compile_incremental(src2, filename)
        return code, True

    def given(_src, _fn):
        return tree
        yield                                           # generador que devuelve el árbol
    code = yield from compile_steps(source, filename, given)
    return code, False


__all__ = ["CompileJobs", "CompileError", "TooBig", "STEP_BUDGET_S", "INFLIGHT_MAX"]
