#!/bin/sh
# Upgrade the libraries that talk to YouTube, which break whenever YouTube changes its
# site, and restart summa only when one of them changed. install-service.sh runs this
# daily from a systemd timer.
set -eu

repo=$(cd "$(dirname "$0")/.." && pwd)
pip="$repo/.venv/bin/pip"

versions() {
    "$pip" list --format=freeze | grep -iE '^(yt-dlp|yt-dlp-ejs|youtube-transcript-api)==' || true
}

before=$(versions)
# Stay on youtube-transcript-api 1.x: a major release may change the API summa calls.
"$pip" install --quiet --upgrade "yt-dlp[default]" yt-dlp-ejs "youtube-transcript-api>=1.2,<2"
after=$(versions)

if [ "$before" = "$after" ]; then
    echo "YouTube libraries already up to date"
    exit 0
fi
echo "Upgraded YouTube libraries:"
echo "$after"
# A running job is put back in the queue and resumes after the restart.
systemctl --user restart summa
