"""Posts the review comment, or updates the bot's existing one.
The only part that gets the bot's token: python -m pr_review.post review.json"""
import json
import os
import sys

import requests

from log import get_logger

from .comment import MARKER
from .github import REPO, gh

log = get_logger()


def whoami():
    try:
        return gh.get('/user')['login']
    except requests.HTTPError:  # an Actions token, which can't look itself up
        return 'github-actions[bot]'


def main(path):
    if not os.path.exists(path):
        log.warning(f'No review at {path}, so nothing to post. The step before will say why')
        return
    with open(path) as file:
        review = json.load(file)
    comments = f'/repos/{REPO}/issues/{review["pr"]}/comments'
    me = whoami()
    ours = [c for c in gh.paged(comments)
            if c['user']['login'] == me and MARKER in (c['body'] or '')]
    if ours and ours[-1]['body'].strip() == review['body'].strip():
        log.info('The comment is already up to date')
    elif ours:
        comment = f'/repos/{REPO}/issues/comments/{ours[-1]["id"]}'
        gh.request('PATCH', comment, json={'body': review['body']})
        log.info(f'Updated the comment on #{review["pr"]}')
    elif review['post']:
        gh.request('POST', comments, json={'body': review['body']})
        log.info(f'Commented on #{review["pr"]}')
    else:
        log.info('Nothing worth saying, so no comment')


if __name__ == '__main__':
    main(sys.argv[1])
