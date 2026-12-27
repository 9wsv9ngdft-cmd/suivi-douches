#!/bin/sh
# Installe Suivi Douches sur ce Mac : il démarre tout seul à l'ouverture de session et redémarre s'il s'arrête.
# Relancer ce script met à jour le programme ; les douches (~/.douches/donnees.json) ne sont jamais touchées.
# Arrêter : launchctl bootout gui/$(id -u)/fr.maison.douches ; rm ~/Library/LaunchAgents/fr.maison.douches.plist
set -eu
ICI=$(cd "$(dirname "$0")/.." && pwd)
NOM=fr.maison.douches
PLIST="$HOME/Library/LaunchAgents/$NOM.plist"
PY=$(command -v python3) || { echo "Python 3 manque sur ce Mac."; exit 1; }
if [ ! -e "$PLIST" ] && lsof -nP -iTCP:8101 -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Le port 8101 est déjà pris par un autre programme. Rien n'est installé."; exit 1
fi
umask 077
mkdir -p "$HOME/.douches/app/polices" "$HOME/Library/LaunchAgents"
chmod 700 "$HOME/.douches"
cp "$ICI/mac/douches.py" "$HOME/.douches/douches.py"
cp "$ICI/index.html" "$ICI/manifest.webmanifest" "$ICI/apple-touch-icon.png" "$ICI/icon-512.png" "$HOME/.douches/app/"
cp "$ICI"/polices/*.woff2 "$HOME/.douches/app/polices/"
cat > "$PLIST" <<FIN
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$NOM</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>$HOME/.douches/douches.py</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$HOME/.douches/journal.log</string>
  <key>StandardErrorPath</key><string>$HOME/.douches/journal.log</string>
</dict></plist>
FIN
launchctl bootout "gui/$(id -u)/$NOM" 2>/dev/null || true
# macOS met parfois quelques secondes à arrêter l'ancien
for essai in 1 2 3 4 5; do
  sleep 1
  launchctl bootstrap "gui/$(id -u)" "$PLIST" 2>/dev/null && break
  [ "$essai" = 5 ] && { echo "Douches n'a pas pu démarrer."; exit 1; }
done
sleep 3
curl -fsS -o /dev/null http://127.0.0.1:8101/ && echo "Douches marche : http://$(scutil --get LocalHostName).local:8101/"
