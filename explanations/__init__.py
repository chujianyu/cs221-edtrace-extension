"""Offline lecture explanation generation, evaluation and extension packaging."""
import os
from pathlib import Path
import sys

# Keep bytecode produced/read by this pipeline out of ignored repository caches.
# Children inherit the same location, including the CPU evaluation worker.
sys.pycache_prefix=str(Path(__file__).resolve().parent/'.cache/python-bytecode')
os.environ['PYTHONPYCACHEPREFIX']=sys.pycache_prefix
