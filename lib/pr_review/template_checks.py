"""Checks on the template, reusing the smoke test's own checks where they fit"""
import copy
import re
import subprocess

import test_template as smoke
from combine import normalize_template

from .checks import BLOCK, WARN, Finding, check, code, plain

# Ends in PASSWORD, SECRET, TOKEN, API_KEY and the like, but not TOKEN_EXPIRY
SECRET_NAME = re.compile(r'(?:^|_)(?:PASSWORD|PASSWD|PASS|SECRET|TOKEN|API_?KEY|PRIVATE_KEY|SALT)'
                         r'(?:_BASE)?$', re.I)


class Collector:
    """Stands in for the smoke test's Result, so its checks report here"""
    def __init__(self):
        self.found = []

    def error(self, message):
        self.found.append(Finding(BLOCK, plain(message)))

    def warn(self, message):
        self.found.append(Finding(WARN, plain(message)))


def smoke_check(fn, *args):
    collector = Collector()
    fn(collector, *args)
    return collector.found


def normalized(app):
    """The template as it would be published, or {} if there isn't one"""
    template = copy.deepcopy(app.template or {})
    if template:
        normalize_template(template)
    return template


def squash(text):
    return re.sub(r'[^a-z0-9]', '', text.lower())


@check(BLOCK, on='app')
def template_loads(app):
    if app.source and app.problem:
        return f'The {code(app.source.name)} template can\'t be used: {app.problem}'


@check(BLOCK, on='app')
def template_valid(app):
    """App sources only: the Local Sources check covers local templates, with the PR's files"""
    if app.source and app.template:
        return smoke_check(smoke.check_fields, app.template)


@check(WARN, on='app')
def source_url(app):
    """A pinned URL, or another copy of the app that it beats or that beats it"""
    if not app.source or not app.template:
        return None
    found = smoke_check(smoke.check_source, normalized(app), app.source)
    # That reads sources/local/ on main, so skip the files this PR changes
    local = [plain(path) for path in app.pr.changed if path.startswith('sources/local/')]
    return [f for f in found if not any(path in f.message for path in local)]


@check(BLOCK, on='app')
def image_exists(app):
    """Containers only. The smoke test deploys stacks for real, images and all"""
    template = normalized(app)
    image = template.get('image')
    if template.get('type') != 1 or not isinstance(image, str):
        return None
    if image.startswith('-'):
        return f'{code(image)} isn\'t a valid image name'
    try:
        arches = smoke.image_arches(image)
    except subprocess.CalledProcessError as err:
        if smoke.rate_limited(err):
            raise  # the registry turned us away, which says nothing about the image
        return f'The image {code(image)} can\'t be found ({plain(smoke.reason(err))})'
    if 'amd64' not in arches:
        return f'The image {code(image)} has no linux/amd64 build'


@check(WARN, on='app')
def logo_loads(app):
    logo = normalized(app).get('logo')
    if logo:
        return smoke_check(smoke.check_logo, logo)


@check(WARN, on='app')
def official_image(app):
    """The image should come from the app's own account, not a third-party rebuild"""
    image = normalized(app).get('image')
    if not isinstance(image, str) or not app.repo:
        return None
    parts = image.split('@')[0].split('/')
    if len(parts) > 1 and ('.' in parts[0] or ':' in parts[0] or parts[0] == 'localhost'):
        parts = parts[1:]  # drop the registry
    namespace = squash(parts[0] if len(parts) > 1 else 'library')
    owners = [squash(part) for part in app.repo.split('/')]
    if not any(namespace in owner or owner in namespace for owner in owners):
        return (f'The image {code(image)} doesn\'t look like it\'s published by '
                f'{code(app.repo)}. Please use the app\'s own official image')


@check(WARN, on='app')
def host_access(app):
    template = normalized(app)
    risky = ['runs privileged'] if template.get('privileged') else []
    binds = [str(volume.get('bind') or '') for volume in template.get('volumes', [])]
    if any('docker.sock' in bind for bind in binds):
        risky.append('mounts the Docker socket')
    if risky:
        return (f'It {" and ".join(risky)}. Only do that if the app can\'t work without it, '
                'and say why in the note')


@check(WARN, on='app')
def no_default_secrets(app):
    for var in normalized(app).get('env', []):
        if SECRET_NAME.search(str(var.get('name', ''))) and var.get('default'):
            yield (f'{code(var["name"])} has a default value, so everyone who deploys it '
                   'would share it. Leave it blank, and say how to generate one')
