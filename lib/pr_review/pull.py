"""What a PR adds, read through the API as plain data, so none of its code ever runs here"""
import csv
import json
import re
from functools import cached_property

import requests

import sources_list
from combine import normalize_string

from .github import REPO, gh

HTML_COMMENT = re.compile(r'<!--.*?-->', re.S)
# Not on a subdomain, as gist.github.com links aren't repos
GITHUB_LINK = re.compile(r'(?<![\w.-])(?:www\.)?github\.com/([\w.-]+)/([\w.-]+)', re.I)
NOT_REPOS = {'user-attachments', 'sponsors', 'orgs', 'apps', 'marketplace', 'features', 'topics'}


def github_repo(text):
    """The first GitHub repo some text links to, other than this one, as owner/name"""
    for owner, name in GITHUB_LINK.findall(str(text or '')):
        full = f'{owner}/{name.rstrip(".").removesuffix(".git")}'
        if owner.lower() not in NOT_REPOS and full.lower() != REPO.lower():
            return full
    return None


def sources_in(text):
    """The usable rows of a sources.csv, by name, as sources_list.load() reads them"""
    found = {}
    for row in csv.reader((text or '').splitlines()):
        cells = [cell.strip() for cell in row]
        if any(cells) and not sources_list.row_problems(cells):
            found.setdefault(cells[0], sources_list.parse(cells))
    return found


def local_templates(path, ref):
    """The titled templates in a sources/local/ file at a commit"""
    text = gh.file(path, ref)
    try:
        templates = json.loads(text)['templates'] if text else []
    except (ValueError, KeyError, TypeError):
        return []  # the Local Sources check reports a broken file
    if not isinstance(templates, list):
        return []
    return [t for t in templates if isinstance(t, dict) and isinstance(t.get('title'), str)]


def key(template):
    """How combine.py tells templates apart (with str(), as a broken type may be a list)"""
    return normalize_string(template['title']), str(template.get('type', 1))


class PullRequest:
    """A PR, and the apps it adds"""
    def __init__(self, number):
        data = gh.get(f'/repos/{REPO}/pulls/{number}')
        files = list(gh.paged(f'/repos/{REPO}/pulls/{number}/files', limit=30))
        self.number = number
        self.author = data['user']['login']
        self.body = HTML_COMMENT.sub('', data['body'] or '').replace('\r\n', '\n')
        self.changed = {f['filename'] for f in files}
        self.head = data['head']['sha']
        # Where it branched off main, as main may have moved on since
        compare = gh.get(f'/repos/{REPO}/compare/{data["base"]["sha"]}...{self.head}')
        self.base = compare['merge_base_commit']['sha']

        self.new_sources, self.changed_sources = self.sources()
        self.apps = [App(self, s.name, source=s) for s in self.new_sources if s.is_app]
        self.apps += self.local_apps(files)

    def sources(self):
        """The sources it adds, and the existing ones it changes or removes"""
        if 'sources.csv' not in self.changed:
            return [], []
        before, after = (sources_in(gh.file('sources.csv', sha)) for sha in (self.base, self.head))
        return ([source for name, source in after.items() if name not in before],
                [source for name, source in before.items() if after.get(name) != source])

    def local_apps(self, files):
        """The templates it adds to sources/local/"""
        for f in files:
            path = f['filename']
            is_local = path.startswith('sources/local/') and path.endswith('.json')
            if not is_local or f['status'] == 'removed':
                continue
            old = {key(t) for t in local_templates(f.get('previous_filename', path), self.base)}
            yield from (App(self, t['title'], template=t)
                        for t in local_templates(path, self.head) if key(t) not in old)

    def section(self, heading):
        """The text under a heading in the PR body, or '' if it's missing"""
        pattern = rf'^#+[ \t]*{heading}[ \t]*$(.*?)(?=^#+\s|\Z)'
        match = re.search(pattern, self.body, re.M | re.S | re.I)
        return match[1].strip() if match else ''


class App:
    """One app a PR adds: a new app source in sources.csv, or a new template in sources/local/"""
    def __init__(self, pr, name, source=None, template=None):
        self.pr, self.name, self.source = pr, name, source
        if template is not None:
            self.loaded = template, None

    @cached_property
    def loaded(self):
        """An app source's template, as (template, None), or (None, why it can't be used)"""
        response = requests.get(self.source.url, timeout=30)
        if response.status_code >= 500 or response.status_code == 429:
            response.raise_for_status()  # their host is having a moment, so skip rather than blame
        if not response.ok:
            return None, f'its URL returns HTTP {response.status_code}'
        try:
            templates = sources_list.templates_in(response.json(), allow_bare=True)
        except ValueError:
            return None, 'its URL doesn\'t return valid JSON'
        if not templates:
            return None, 'there\'s no template at its URL'
        if len(templates) > sources_list.MAX_APP_TEMPLATES:
            return None, (f'its URL has {len(templates)} templates, but an app source can only '
                          f'have {sources_list.MAX_APP_TEMPLATES}')
        if not isinstance(templates[0], dict):
            return None, 'its template isn\'t a JSON object'
        return templates[0], None

    @property
    def template(self):
        return self.loaded[0]

    @property
    def problem(self):
        return self.loaded[1]

    @cached_property
    def repo(self):
        """The app's GitHub repo as owner/name, from sources.csv, then the template, then the PR"""
        def links():
            if self.source:
                yield self.source.maintainer
            template = self.template or {}
            repository = template.get('repository')
            yield template.get('description')
            yield template.get('note')
            yield repository.get('url') if isinstance(repository, dict) else None
            yield self.pr.body
        return next(filter(None, map(github_repo, links())), None)
