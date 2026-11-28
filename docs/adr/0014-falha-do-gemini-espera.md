# 0014. Qualquer falha do Gemini espera, e o Kokoro deixa de publicar

- Status: Aceito
- Data: 2026-11-28
- Revisa: [ADR 0001](0001-tts-gemini-com-fallback-kokoro.md), que mandava as falhas do Gemini para o Kokoro
- Estende: [ADR 0011](0011-cota-esgotada-espera.md), da cota esgotada para qualquer falha

## Contexto

O ADR 0011 tirou a cota esgotada do Kokoro: o episódio espera a renovação, porque "voz ruim fica para sempre no feed; um dia de atraso some no dia seguinte". As outras falhas do Gemini (503 e timeout depois das 4 tentativas, credencial inválida, falha ao criar o cliente) continuaram indo para o Kokoro, em que as personas dividem vozes (`pf_dora`, `pm_santa`) e a fala sai sem emoção.

Desde a estreia, isso aconteceu uma vez (#4, 12/11, antes do ADR 0011). Mesmo assim, o `publicar.yml` instalava o extra `kokoro`, com PyTorch, e o `espeak-ng` a cada publicação, só para esse caso.

O argumento do ADR 0011 não depende do motivo da falha: a voz do Kokoro fica no feed do mesmo jeito.

## Decisão

Decisão do Lucas, na lapidação da #28 (28/11).

- **Nenhuma falha do Gemini publica no Kokoro.** Uma falha que não é `RequisicaoRecusada` (pedido inválido, que segue reprovando o roteiro) deixa o episódio aguardando, pelo mesmo caminho da cota: `aguardando_cota.json` na pasta, issue `incidente` do episódio, card "Próximo" do site com o aviso de problema interno, que já não citava a cota, e nova tentativa às 08:15 UTC ou num disparo manual.
- **O motivo fica registrado.** O `aguardando_cota.json` passa a ter `motivo` (`cota` ou `indisponivel`) e o `erro` da última tentativa; o início (`desde`) continua o da primeira falha. A issue tem o título do motivo: "Cota do Gemini esgotada: &lt;id&gt; aguardando" ou "Gemini indisponível: &lt;id&gt; aguardando". A de indisponibilidade lembra que um 401 ou 403 não se resolve sozinho. Ao publicar, a issue de cada motivo que estiver aberta fecha.
- **O fallback sai da publicação:** `tts.fallback` sai da config, o aviso e a issue "Episódio publicado com fallback de voz" deixam de existir, e o `publicar.yml` instala só `gemini` e `qa-voz`, sem PyTorch e sem `espeak-ng`. O QA de voz perde o ramo "não aplicável no fallback".

O provedor `kokoro` continua no código, para o `teste_vozes`. Os `publicacao.json` seguem com `tts.fallback`, agora sempre `false`, para ficarem iguais aos dos episódios antigos.

## Alternativas descartadas

- **Candidata automática no Gemini depois do Kokoro** (a proposta original da #28): o Kokoro publica, e a execução seguinte dispara uma regravação. Mantém o ritmo diário, mas a voz ruim fica no ar por um ou dois dias, e é código para um caso que aconteceu uma vez.
- **Manter o fallback com regravação manual.** É o que havia, e depende de alguém notar.

## Consequências

Positivas:

- Nenhum episódio vai ao ar com as vozes do Kokoro.
- A publicação diária deixa de baixar o PyTorch.
- Um só caminho de falha do Gemini, com o motivo explícito no arquivo e na issue.

Negativas:

- Uma instabilidade longa do Gemini atrasa o episódio do dia, e a fila inteira anda um dia, como na cota.
- Credencial inválida também espera: a nova tentativa não resolve sozinha. A issue avisa no mesmo dia.
- O arquivo continua se chamando `aguardando_cota.json`, de quando a cota era o único motivo. Renomear mexe em código, workflows, docs e testes, e fica para uma limpeza à parte.

## Quando revisar

Se o Gemini passar a falhar com frequência fora da cota, a ponto de atrasar a fila mais de uma vez por mês: aí uma retentativa em poucas horas, antes das 08:15 UTC, ou um segundo provedor com vozes à altura, passa a valer a pena.
