# Made-up files in an empty HOME (a .screen file's setup)
set -eu
cd "$HOME"
mkdir -p Documents Pictures Music Downloads "Kite festival"
printf 'XDG_DOCUMENTS_DIR="$HOME/Documents"\nXDG_PICTURES_DIR="$HOME/Pictures"\nXDG_MUSIC_DIR="$HOME/Music"\nXDG_DOWNLOAD_DIR="$HOME/Downloads"\n' > .config/user-dirs.dirs
echo "Buy string, tape and two kites." > "Weekend plans.md"
echo "A shopping list" > "Shopping list.txt"
head -c 250000 /dev/zero > "Flight booking.pdf"
echo "a,b" > "Budget 2027.csv"
find . -path './.*' -prune -o -exec touch -d '2026-12-16 10:02' {} +
