#!/bin/sh
# A made-up session for the pictures of Terminal; waits with a prompt.
p='\033[1;32msam@kite\033[0m:\033[1;34m~\033[0m$ '
q='\033[1;32msam@kite\033[0m:\033[1;34m~/Projects/garden-log\033[0m$ '
printf '%b%s\n' "$p" 'df -h /'
printf 'Filesystem  Size  Used Avail Use%% Mounted on\n/dev/sda2   118G   38G   74G  34%% /\n'
printf '%b%s\n' "$p" 'cd Projects/garden-log'
printf '%b%s\n' "$q" 'git status -sb'
printf '## \033[32mmain\033[0m...\033[31morigin/main\033[0m [ahead \033[32m1\033[0m]\n \033[31mM\033[0m notes.md\n\033[31m??\033[0m photos/\n'
printf '%b%s\n' "$q" 'git push'
printf 'Enumerating objects: 5, done.\nWriting objects: 100%% (3/3), 412 bytes, done.\nTo https://example.org/sam/garden-log.git\n   4e1c9a2..b7d03f5  main -> main\n'
printf '%b' "$q"
printf '\033]0;garden-log\007'
exec cat
