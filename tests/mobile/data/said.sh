#!/bin/sh
# said.sh PROGRAM...: stand-ins in $HOME/fake/bin that do nothing but write down how they were started, for does.py
mkdir -p "$HOME/fake/bin"
for name in "$@"; do
    # shellcheck disable=SC2016 # for the stand-in, not for here
    printf '#!/bin/sh\necho "ran %s $*" >> "%s/fake/asked.log"\n' "$name" "$HOME" > "$HOME/fake/bin/$name"
    chmod 755 "$HOME/fake/bin/$name"
done
