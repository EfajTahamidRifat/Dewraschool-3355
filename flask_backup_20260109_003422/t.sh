#!/bin/bash

echo "🔧 Flask 3.x auto-fix started..."

PROJECT_DIR=$(pwd)
BACKUP_DIR="$PROJECT_DIR/flask_backup_$(date +%Y%m%d_%H%M%S)"

mkdir -p "$BACKUP_DIR"

echo "📦 Backup directory created: $BACKUP_DIR"

FILES=$(grep -rl "@app.before_first_request" .)

if [ -z "$FILES" ]; then
    echo "✅ No before_first_request found. Nothing to fix."
    exit 0
fi

for FILE in $FILES; do
    echo "📝 Fixing: $FILE"
    cp "$FILE" "$BACKUP_DIR/$(basename "$FILE")"

    sed -i '
    s/@app.before_first_request/_flask3_init_done = False\n\n@app.before_request/g
    ' "$FILE"

    sed -i '
    /@app.before_request/{n; s/def /def _flask3_init_wrapper_/}
    ' "$FILE"

    sed -i '
    /def _flask3_init_wrapper_/a\
    \ \ \ \ global _flask3_init_done\n\
    \ \ \ \ if _flask3_init_done:\n\
    \ \ \ \ \ \ \ \ return\n\
    \ \ \ \ _flask3_init_done = True
    ' "$FILE"
done

echo "✅ Flask 3.x fix applied successfully!"
echo "🛡 Backup saved in: $BACKUP_DIR"
