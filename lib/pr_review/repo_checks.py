"""Checks on the app's own repo: is it open source, established and looked after"""
import functools
import re

from .checks import BLOCK, WARN, age, check, code, days_since
from .github import gh

MIN_AGE_DAYS = 183  # about 6 months
STALE_DAYS = 90
MIN_STARS = 50
AI_SHARE = 0.8  # of its recent commits
NO_LICENSE = (None, 'NOASSERTION', 'OTHER')  # none, or one GitHub can't identify
AI_COMMIT = re.compile(r'^co-authored-by:.*\b(?:claude|copilot|cursor|devin|codex|gemini|jules'
                       r'|aider)\b|generated with \[?claude code', re.I | re.M)

QUERY = '''query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    nameWithOwner createdAt pushedAt stargazerCount isFork isArchived isSecurityPolicyEnabled
    licenseInfo { spdxId }
    owner { login }
    releases { totalCount }
    tags: refs(refPrefix: "refs/tags/") { totalCount }
    defaultBranchRef { target { ... on Commit { history(first: 30) { nodes { message } } } } }
  }
}'''


@functools.cache
def lookup(full_name):
    owner, name = full_name.split('/')
    return gh.graphql(QUERY, owner=owner, name=name)['repository']


def repo_check(level):
    """Registers a check on the app's repo, skipped if there isn't one (repo_found says why)"""
    def register(fn):
        @functools.wraps(fn)
        def run(app):
            r = lookup(app.repo) if app.repo else None
            return fn(r) if r else None
        check(level, on='app')(run)
        return fn
    return register


@check(BLOCK, on='app')
def repo_found(app):
    if not app.repo:
        return ('Couldn\'t find the app\'s source code. Link its GitHub repo at the end of the '
                'template\'s description, like `Source: https://github.com/you/app`')
    if not lookup(app.repo):
        return f'{code(app.repo)} doesn\'t exist, or isn\'t public'


@repo_check(BLOCK)
def open_source(r):
    if (r['licenseInfo'] or {}).get('spdxId') in NO_LICENSE:
        return (f'{code(r["nameWithOwner"])} needs an open source license that GitHub recognises, '
                'as we only list open source apps')


@repo_check(BLOCK)
def established(r):
    days = days_since(r['createdAt'])
    if days < MIN_AGE_DAYS:
        return (f'{code(r["nameWithOwner"])} is only {age(days)} old. '
                'We list apps once they\'ve been around for at least 6 months')


@repo_check(BLOCK)
def not_archived(r):
    if r['isArchived']:
        return f'{code(r["nameWithOwner"])} is archived, and we only list maintained apps'


@repo_check(BLOCK)
def security_contact(r):
    if r['isSecurityPolicyEnabled']:
        return None
    if not gh.get(f'/repos/{r["nameWithOwner"]}/private-vulnerability-reporting')['enabled']:
        return (f'{code(r["nameWithOwner"])} needs a `SECURITY.md` or private vulnerability '
                'reporting turned on, so people have a safe way to report security issues')


@repo_check(WARN)
def maintained(r):
    days = days_since(r['pushedAt'])
    if days > STALE_DAYS:
        return f'{code(r["nameWithOwner"])} has had no commits for {age(days)}'


@repo_check(WARN)
def not_a_fork(r):
    if r['isFork']:
        return f'{code(r["nameWithOwner"])} is a fork. Is it the app\'s main, maintained repo?'


@repo_check(WARN)
def has_releases(r):
    if not r['releases']['totalCount'] and not r['tags']['totalCount']:
        return f'{code(r["nameWithOwner"])} has no releases or tags yet'


@repo_check(WARN)
def has_users(r):
    if r['stargazerCount'] < MIN_STARS:
        return (f'{code(r["nameWithOwner"])} has {r["stargazerCount"]} stars. We usually list '
                f'apps once they have a few users (around {MIN_STARS} stars)')


@repo_check(WARN)
def mostly_human(r):
    branch = r['defaultBranchRef']  # None in an empty repo
    commits = branch['target']['history']['nodes'] if branch else []
    written_with_ai = sum(bool(AI_COMMIT.search(commit['message'])) for commit in commits)
    if len(commits) >= 10 and written_with_ai >= AI_SHARE * len(commits):
        return (f'Most recent commits to {code(r["nameWithOwner"])} were written with AI tools, '
                'so expect a closer review')


@repo_check(WARN)
def no_open_advisories(r):
    # This endpoint pages by cursor, not page number, and 100 is plenty
    path = f'/repos/{r["nameWithOwner"]}/security-advisories'
    for advisory in gh.get(path, state='published', per_page=100):
        vulnerabilities = advisory.get('vulnerabilities') or []
        unpatched = any(not v.get('patched_versions') for v in vulnerabilities)
        if advisory['severity'] in ('critical', 'high') and unpatched:
            return (f'{code(r["nameWithOwner"])} has a published {advisory["severity"]} '
                    'security advisory with no fix yet')


@check(WARN, on='app')
def submitter_involved(app):
    """App sources are for authors publishing their own app"""
    r = lookup(app.repo) if app.source and app.repo else None
    author = app.pr.author.lower()
    if not r or r['owner']['login'].lower() == author:
        return None
    contributors = gh.paged(f'/repos/{r["nameWithOwner"]}/contributors', limit=5)
    if author not in {c['login'].lower() for c in contributors}:
        return (f'You don\'t seem to own or contribute to {code(r["nameWithOwner"])}. '
                'App sources are for authors listing their own app, '
                'so please say how you\'re involved')
