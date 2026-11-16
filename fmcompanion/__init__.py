"""FM24 Companion."""
import os as _os

# numpy's OpenBLAS commits buffers per CPU core (~750 MB on this PC) though the app never does big linear algebra
for _k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    _os.environ.setdefault(_k, "1")
__version__ = "0.1.0"
