"""Checks a PR against the contributing requirements, then prints the comment to leave"""
import argparse
import json
import os
import sys

from log import banner, get_logger

# Importing the checks registers them
from . import pr_checks, repo_checks, template_checks  # noqa: F401
from .checks import BLOCK, run
from .comment import render
from .pull import PullRequest

log = get_logger()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pr', type=int, default=os.environ.get('PR_NUMBER'),
                        required=not os.environ.get('PR_NUMBER'),
                        help='the PR number (or set PR_NUMBER)')
    parser.add_argument('--out', metavar='FILE',
                        help='save the comment as JSON for post.py, rather than print it')
    args = parser.parse_args()
    banner('PR review', f'Check PR #{args.pr} against the contributing requirements')

    pr = PullRequest(args.pr)
    adds = f': {", ".join(app.name for app in pr.apps)}' if pr.apps else ''
    log.info(f'#{pr.number} by {pr.author} adds {len(pr.apps)} app(s){adds}')
    findings = run(pr)
    body = render(findings, bool(pr.apps))

    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as file:
            file.write(body)
    if args.out:
        with open(args.out, 'w') as file:
            json.dump({'pr': pr.number, 'body': body, 'post': bool(pr.apps or findings)}, file)
    else:
        print(body)

    blocking = sum(f.level == BLOCK for f in findings)
    if blocking:
        log.error(f'{blocking} requirement(s) not met, see the comment')
        sys.exit(1)
    log.info('Everything required is in place')


if __name__ == '__main__':
    main()
