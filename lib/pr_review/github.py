"""A tiny GitHub API client, with just what the PR review needs"""
import os

import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

API = 'https://api.github.com'
REPO = os.environ.get('GITHUB_REPOSITORY', 'lissy93/portainer-templates')


class GitHub:
    def __init__(self, token):
        self.session = requests.Session()
        self.session.headers.update({
            'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28',
            'User-Agent': 'portainer-templates-pr-review',
        })
        if token:
            self.session.headers['Authorization'] = f'Bearer {token}'
        # Retries reads when GitHub has a blip, but never a post, so a comment can't go up twice
        retry = Retry(total=3, backoff_factor=2, status_forcelist=(500, 502, 503, 504))
        self.session.mount(API, HTTPAdapter(max_retries=retry))

    def request(self, method, path, **kwargs):
        response = self.session.request(method, API + path, timeout=30, **kwargs)
        response.raise_for_status()
        return response

    def get(self, path, **params):
        return self.request('GET', path, params=params).json()

    def paged(self, path, limit=10, **params):
        """Each item of a list endpoint, up to `limit` pages of 100"""
        for page in range(1, limit + 1):
            items = self.get(path, per_page=100, page=page, **params)
            yield from items
            if len(items) < 100:
                break

    def file(self, path, ref):
        """A file in this repo at a commit, even a fork's, or None if it isn't there"""
        try:
            return self.request('GET', f'/repos/{REPO}/contents/{path}', params={'ref': ref},
                                headers={'Accept': 'application/vnd.github.raw'}).text
        except requests.HTTPError as err:
            if err.response.status_code == 404:
                return None
            raise

    def graphql(self, query, **variables):
        """The query's data. A repo that doesn't exist comes back as None, not an error"""
        payload = {'query': query, 'variables': variables}
        body = self.request('POST', '/graphql', json=payload).json()
        if body.get('data') is None:
            raise RuntimeError(f'GraphQL query failed: {body.get("errors")}')
        return body['data']


gh = GitHub(os.environ.get('GITHUB_TOKEN'))
