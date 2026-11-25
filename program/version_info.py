import json
from pathlib import Path
RELEASE=json.loads(Path(__file__).with_name('VERSION.json').read_text(encoding='utf-8'))
VERSION_LABEL='v'+RELEASE['version']+' · 修改于 '+RELEASE['modified_at']+'（北京时间）'
