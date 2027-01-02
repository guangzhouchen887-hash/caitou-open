from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from program.disclosed_roe import load_catalog


def check_catalog():
    return sum(map(len, load_catalog().values()))


if __name__ == '__main__':
    print(f'Validated {check_catalog()} annual ROE disclosure versions')
