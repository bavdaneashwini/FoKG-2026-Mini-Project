"""Run the team fact checker with the submission strategy by default."""
from pathlib import Path
import subprocess
import sys

if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    subprocess.run([sys.executable, '-B', '-u', str(root / 'factCheck.py'), *sys.argv[1:]], cwd=root, check=True)
