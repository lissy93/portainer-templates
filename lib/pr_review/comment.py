"""Turns what the checks found into the PR comment"""
import re

from .checks import BLOCK, INFO, WARN
from .github import REPO

MARKER = '<!-- pr-review -->'  # how post.py finds the comment to update
REQUIREMENTS = f'https://github.com/{REPO}/blob/main/.github/CONTRIBUTING.md#requirements'
MAX_LENGTH = 500


def clean(message):
    """One capped line, with any @mention broken, so the bot never pings anyone"""
    message = ' '.join(message.split())
    if len(message) > MAX_LENGTH:
        message = message[:MAX_LENGTH - 1] + '…'
    return re.sub(r'@(?=\w)', '@\N{ZERO WIDTH SPACE}', message)


def render(findings, adds_app):
    found = {level: [clean(f.message) for f in findings if f.level == level]
             for level in (BLOCK, WARN, INFO)}
    lines = [MARKER, '### 🤖 PR review', '']
    if found[BLOCK]:
        lines += ['Thanks for the PR! A few things need sorting before it can be reviewed:', '']
        lines += [f'- ❌ {message}' for message in found[BLOCK]]
    elif adds_app:
        lines.append('✅ Everything required is in place, thanks! '
                     'A maintainer will take a look soon.')
    else:
        lines.append('✅ All good, thanks!')
    if found[WARN]:
        lines += ['', 'Also worth a look:', '']
        lines += [f'- ⚠️ {message}' for message in found[WARN]]
    if found[INFO]:
        lines += ['', '<details><summary>For the maintainer</summary>', '']
        lines += [f'- {message}' for message in found[INFO]]
        lines += ['', '</details>']
    lines += ['', f'<sub>Checked against our [requirements]({REQUIREMENTS}). '
                  'This comment updates itself when you push or edit the PR.</sub>']
    return '\n'.join(lines) + '\n'
