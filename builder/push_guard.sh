#!/bin/bash
# Push HEAD to origin/<branch> only if the remote branch is still at <expected-sha>.
# Plain fast-forward push: never forces, never rebases data.
# Usage: builder/push_guard.sh <expected-sha> <branch>
set -euo pipefail
expected="$1"; branch="$2"
remote=$(git ls-remote origin "refs/heads/$branch" | cut -f1)
if [ "$remote" != "$expected" ]; then
  echo "push_guard: remote $branch is at ${remote:-nothing}, expected $expected; not pushing" >&2
  exit 1
fi
git push origin "HEAD:refs/heads/$branch"
