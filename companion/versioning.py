"""Single program version and strict numeric release comparison."""
import json,re
from pathlib import Path

def version_tuple(value):
    if not isinstance(value,str)or not re.fullmatch(r'\d+\.\d+\.\d+(?:\.\d+)?',value):raise ValueError('Release version must be numeric, for example 0.2.5')
    parts=tuple(int(x)for x in value.split('.'))
    return parts+(0,)*(4-len(parts))

def current_version(bundle=None):
    root=Path(bundle)if bundle is not None else Path(__file__).resolve().parent.parent
    p=root/'version.json'
    if p.exists():value=json.loads(p.read_text('utf-8-sig'))['version']
    else:
        text=(root/'dst_auto_korean/modinfo.lua').read_text('utf-8-sig')
        value=re.search(r'\bversion\s*=\s*[\x27"]([^\x27"]+)',text)[1]
    version_tuple(value);return value
VERSION=current_version()
