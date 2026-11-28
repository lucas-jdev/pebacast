#!/usr/bin/env bash
# Gera as imagens publicadas do site a partir das artes em assets/:
#   site/capa-software.jpg (3000x3000), capa do podcast no feed, de assets/capa.svg
#   site/capa-512.jpg (512x512), a mesma capa reduzida para a tela de bloqueio do celular (Media Session)
#   site/og.jpg (1200x630), prévia de compartilhamento (Open Graph), de assets/og.svg
#   site/apple-touch-icon.png (180x180) e site/favicon.ico (48x48), de site/favicon.svg
# Precisa do Chrome (ou de outro Chromium em $CHROME) e do ffmpeg.
set -euo pipefail

raiz="$(cd "$(dirname "$0")/.." && pwd)"
chrome="${CHROME:-chrome}"
temp="$(mktemp -d)"
trap 'rm -rf "$temp"' EXIT
# No Git Bash do Windows o Chrome precisa de caminhos C:/...
caminho() { if command -v cygpath >/dev/null; then cygpath -m "$1"; else echo "$1"; fi; }

renderizar() {
  local arte="$1" largura="$2" altura="$3" destino="$4"
  "$chrome" --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=1 \
    --allow-file-access-from-files --window-size="$largura,$altura" --virtual-time-budget=8000 \
    --screenshot="$(caminho "$temp/imagem.png")" "file:///$(caminho "$raiz/assets/$arte")" 2>/dev/null
  # 4:2:0 e qualidade 4 deixam a capa abaixo dos 512 KB que o Apple recomenda.
  ffmpeg -loglevel error -y -i "$temp/imagem.png" -pix_fmt yuvj420p -q:v 4 "$raiz/site/$destino"
  echo "site/$destino: $(wc -c < "$raiz/site/$destino") bytes"
}

icone() {
  local tamanho="$1" destino="$2"
  "$chrome" --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=1 \
    --window-size="$tamanho,$tamanho" --default-background-color=00000000 \
    --screenshot="$(caminho "$temp/icone.png")" "file:///$(caminho "$raiz/site/favicon.svg")" 2>/dev/null
  ffmpeg -loglevel error -y -i "$temp/icone.png" "$raiz/site/$destino"
  echo "site/$destino: $(wc -c < "$raiz/site/$destino") bytes"
}

renderizar capa.svg 3000 3000 capa-software.jpg
# A arte é desenhada em 3000 px fixos: a versão pequena sai reduzindo a grande.
ffmpeg -loglevel error -y -i "$raiz/site/capa-software.jpg" -vf scale=512:512 -q:v 4 "$raiz/site/capa-512.jpg"
echo "site/capa-512.jpg: $(wc -c < "$raiz/site/capa-512.jpg") bytes"
renderizar og.svg 1200 630 og.jpg
icone 180 apple-touch-icon.png
icone 48 favicon.ico
