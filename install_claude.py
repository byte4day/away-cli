"""Add or remove the opt-in Claude hook without replacing existing hooks."""
import json, os, shlex, sys, tempfile
from pathlib import Path

root=Path(__file__).resolve().parent
cfg=Path.home()/'.claude/settings.json'
cfg.parent.mkdir(mode=0o700,exist_ok=True)
launcher=Path.home()/'.local/bin/claude-away'
launcher.parent.mkdir(parents=True,exist_ok=True)
command=shlex.join([sys.executable,'-I',str(root/'claude_hook.py')])
script='#!/bin/sh\n# Away CLI Claude launcher\nexport AWAY_CLAUDE=1\nexec claude "$@"\n'
if launcher.exists() and launcher.read_text()!=script:
    sys.exit('An unrelated claude-away command already exists.')
settings=json.loads(cfg.read_text()) if cfg.exists() else {}
if cfg.is_symlink():
    sys.exit('Cannot replace a symlinked settings file.')
groups=settings.setdefault('hooks',{}).setdefault('PermissionRequest',[])
entry={'hooks':[{'type':'command','command':command,'timeout':1110}]}
if '--remove' in sys.argv:
    if entry in groups:
        groups.remove(entry)
    if not groups:
        settings['hooks'].pop('PermissionRequest')
    if not settings['hooks']:
        settings.pop('hooks')
    launcher.unlink(missing_ok=True)
else:
    if entry not in groups:
        groups.append(entry)
    launcher.write_text(script)
    launcher.chmod(0o755)
with tempfile.NamedTemporaryFile('w',dir=cfg.parent,delete=False) as f:
    json.dump(settings,f,indent=2)
    f.write('\n')
os.replace(f.name,cfg)
