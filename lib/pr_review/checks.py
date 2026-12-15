"""The check registry. A check that crashes is logged and skipped,
so a hiccup on our side never ends up in the comment"""
import re
from datetime import datetime, timezone
from typing import NamedTuple

from log import get_logger

log = get_logger()

BLOCK, WARN, INFO = 'block', 'warn', 'info'  # must fix, worth a look, just for the maintainer
CHECKS = []


class Finding(NamedTuple):
    level: str
    message: str


def check(level, on):
    """Registers a check, to run once per PR (on='pr'), once if it adds apps ('apps'),
    or once per app ('app'). It returns or yields messages, or Findings to pick a level"""
    def register(fn):
        CHECKS.append((fn, level, on))
        return fn
    return register


def code(text):
    """Text from the PR as inline code, so it shows as written"""
    return '`' + ' '.join(str(text).replace('`', "'").split())[:100] + '`'


def plain(text):
    """Text from the PR as plain text, so none of it renders as markdown or HTML"""
    return re.sub(r'([\\`*_\[\]<>])', r'\\\1', str(text))


def days_since(timestamp):
    then = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
    return (datetime.now(timezone.utc) - then).days


def age(days):
    return f'{days // 30} months' if days >= 60 else f'{days} days'


def targets(pr, on):
    if on == 'app':
        return pr.apps
    return [pr] if on == 'pr' or pr.apps else []


def collect(result, level):
    """What a check returned or yielded, as Findings"""
    if result is None:
        return []
    items = [result] if isinstance(result, (str, Finding)) else list(result)
    return [item if isinstance(item, Finding) else Finding(level, item) for item in items]


def run(pr):
    """Every check that applies to the PR"""
    found = []
    for fn, level, on in CHECKS:
        for target in targets(pr, on):
            name = fn.__name__ + (f' ({target.name})' if on == 'app' else '')
            try:
                results = collect(fn(target), level)
            except Exception as err:
                log.warning(f'Skipped {name}, as it crashed ({type(err).__name__}: {err})',
                            exc_info=True)
                continue
            for result in results:
                log.info(f'✗ {name}: [{result.level}] {result.message}')
            if not results:
                log.info(f'✓ {name}')
            # Say which app a problem is with, if there's more than one
            prefix = f'{code(target.name)}: ' if on == 'app' and len(pr.apps) > 1 else ''
            found += [result._replace(message=prefix + result.message) for result in results]
    return found
