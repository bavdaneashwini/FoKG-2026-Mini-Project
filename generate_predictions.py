"""Run the evaluated batch fact checker without loading legacy models."""
from pathlib import Path
import subprocess
import sys

if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    subprocess.run([sys.executable, '-u', str(root / 'factCheck.py')], cwd=root, check=True)
