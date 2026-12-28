set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
cd ~/qusios_proxy
mkdir -p backup && cp *.py requirements.txt backup/
cp "$SRC"/*.py "$SRC"/worker.js .
sed -i '/oplus[-_]ota/Id' requirements.txt
printf '\noplus-ota==0.1.0\n' >> requirements.txt
pip install oplus-ota==0.1.0
python -c "from ota_fetch import latest; p = latest('PJY110', 'CN'); print(p.version, p.url) if p else print('NO LINK')"
