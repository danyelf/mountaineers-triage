#!/bin/bash
# Open iTerm with `uv run scripts/triage.py` in the repo. Invoked by SwiftBar.
set -euo pipefail

REPO="/Users/danyel/code/MISC/gmail-mountaineer-events"
UV="/Users/danyel/.local/bin/uv"

osascript <<EOF
tell application "iTerm"
  activate
  if (count of windows) is 0 then
    create window with default profile
  else
    tell current window to create tab with default profile
  end if
  tell current session of current window
    write text "cd ${REPO} && ${UV} run scripts/triage.py"
  end tell
end tell
EOF
