"""Checks PRs that add an app against .github/CONTRIBUTING.md#requirements, then comments

Run it from lib/, with any GitHub token:
  GITHUB_TOKEN=$(gh auth token) python -m pr_review --pr 123

Prints the comment it would leave. In CI, post.py posts it as the bot.
"""
