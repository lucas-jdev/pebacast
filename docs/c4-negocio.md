# Modelo C4 do Pebacast

Dois níveis do [modelo C4](https://c4model.com): o **contexto**, que mostra quem usa o Pebacast e do que ele depende, e os **contêineres**, que mostram as partes que entregam esse valor. Os níveis de componente e de código ficam no próprio código (`src/podcast/`, `votos/`).

## Nível 1 · Contexto

O Pebacast entrega todo dia uma conversa de 15 a 20 minutos sobre arquitetura de software, seguindo um currículo em 7 sagas. Os roteiros são escritos e revisados por IA, contra referências que o Lucas verificou.

```mermaid
flowchart TB
    classDef pessoa fill:#15110c,stroke:#15110c,color:#efe4c8
    classDef sistema fill:#f2c53d,stroke:#15110c,color:#15110c,stroke-width:3px
    classDef externo fill:#efe4c8,stroke:#15110c,color:#15110c

    ouvinte["<b>Ouvinte</b><br/>[pessoa]<br/>dev que quer evoluir<br/>em arquitetura"]:::pessoa
    lucas["<b>Lucas</b><br/>[pessoa]<br/>curador: monta o currículo,<br/>verifica referências, lê o retorno"]:::pessoa

    pebacast["<b>Pebacast</b><br/>[sistema]<br/>escreve, revisa, narra e publica<br/>um episódio por dia"]:::sistema

    claude["<b>Claude</b><br/>[sistema externo]<br/>roteirista e revisor"]:::externo
    noticias["<b>Fontes na web</b><br/>[sistema externo]<br/>notícias e referências"]:::externo
    gemini["<b>Gemini API</b><br/>[sistema externo]<br/>voz das personas"]:::externo
    apps["<b>Apps de podcast</b><br/>[sistema externo]<br/>AntennaPod, Spotify,<br/>YouTube Music"]:::externo
    buscadores["<b>Buscadores</b><br/>[sistema externo]<br/>Google e Bing, de onde as IAs<br/>tiram o que buscam na web"]:::externo
    sherpa["<b>Release do sherpa-onnx</b><br/>[sistema externo]<br/>modelo de voz do QA de voz"]:::externo
    hf["<b>Hugging Face</b><br/>[sistema externo]<br/>modelo do Whisper do QA de texto"]:::externo

    ouvinte -- "ouve episódios" --> apps
    apps -- "assinam o feed RSS" --> pebacast
    ouvinte -- "lê transcrição, vota<br/>e manda recado pelo site" --> pebacast
    lucas <-- "cura o currículo e as referências;<br/>recebe votos, recados e issues" --> pebacast
    pebacast -- "pede roteiro e revisão" --> claude
    claude -- "busca notícia e<br/>checa afirmações" --> noticias
    pebacast -- "sintetiza o diálogo" --> gemini
    pebacast -- "avisa o que mudou" --> buscadores
    ouvinte -- "pergunta a uma IA,<br/>que busca no índice" --> buscadores
    pebacast -- "baixa o modelo de voz,<br/>conferido pelo SHA-256" --> sherpa
    pebacast -- "baixa o Whisper,<br/>na revisão fixa" --> hf
```

| Elemento | Valor para o negócio |
|---|---|
| Ouvinte | Aprende arquitetura em doses diárias, a partir de casos reais e com o raciocínio dos trade-offs. |
| Lucas | Controla o que é ensinado (currículo e referências) sem escrever cada episódio. |
| Claude | Escala a escrita, e a revisão independente reduz o risco de afirmação errada. |
| Gemini API | Dá vozes distintas às personas. Sem ela, o episódio espera, em vez de sair com vozes piores ([ADR 0014](adr/0014-falha-do-gemini-espera.md)). |
| Apps de podcast | Distribuição sem custo, pelo padrão RSS. |
| Buscadores | Quem pergunta a uma IA sobre o Pebacast só recebe resposta se o site estiver no índice do Google (Gemini) e do Bing (ChatGPT, Copilot). |
| Release do sherpa-onnx | Hospeda o modelo de voz (WeSpeaker ResNet34-LM, CC BY 4.0) com que o QA de voz pega a troca de timbre. Se ele sumir, o QA de voz deixa de rodar, e nada é segurado ([ADR 0012](adr/0012-qa-de-voz.md)). |
| Hugging Face | Hospeda o Whisper `small` (`Systran/faster-whisper-small`), o terceiro transcritor do QA de texto, de outra família que os Gemini: só a divergência que ele também ouve vira issue. Se ele sumir sem o modelo no cache, o QA de texto deixa de rodar, e nada é segurado ([ADR 0015](adr/0015-whisper-portao-do-qa-de-texto.md)). |

## Nível 2 · Contêineres

```mermaid
flowchart TB
    classDef pessoa fill:#15110c,stroke:#15110c,color:#efe4c8
    classDef ia fill:#cdb8ea,stroke:#15110c,color:#15110c
    classDef conteiner fill:#a9c8ec,stroke:#15110c,color:#15110c
    classDef dados fill:#c6dc8e,stroke:#15110c,color:#15110c
    classDef externo fill:#efe4c8,stroke:#15110c,color:#15110c

    lucas["<b>Lucas</b><br/>[pessoa]"]:::pessoa
    ouvinte["<b>Ouvinte</b><br/>[pessoa]"]:::pessoa

    revisor["<b>Revisor</b><br/>[subagente Claude]<br/>checa afirmações,<br/>sem o contexto do roteirista"]:::ia
    rotina["<b>Rotina do roteirista</b><br/>[Claude Code agendado]<br/>seleciona, busca notícia,<br/>escreve e corrige"]:::ia
    watchdog["<b>Watchdog</b><br/>[GitHub Actions, a cada 6 h]<br/>avisa se a rotina parar"]:::conteiner
    capturar["<b>Capturar prints</b><br/>[GitHub Actions, PR que muda o site]<br/>fotografa as seções do main e do PR,<br/>só com leitura"]:::conteiner
    alvos["<b>Alvos de toque</b><br/>[GitHub Actions, PR que muda o site]<br/>mede no celular os controles<br/>abaixo de 44 px, só com leitura"]:::conteiner
    comentar["<b>Comentar prints</b><br/>[GitHub Actions, código do main]<br/>valida o artefato e comenta<br/>antes e depois no PR"]:::conteiner
    downloads["<b>Downloads</b><br/>[GitHub Actions, toda segunda]<br/>soma os downloads do MP3 no ar<br/>de cada episódio"]:::conteiner
    pronuncia["<b>Teste de pronúncia</b><br/>[GitHub Actions, manual]<br/>amostras cegas, num pré-release,<br/>das variantes de pronúncia"]:::conteiner
    motion["<b>Pebamotion</b><br/>[CLI local: Python + Chromium + ffmpeg]<br/>trailers animados dos episódios<br/>para as redes"]:::conteiner

    repo[("<b>Repositório</b><br/>[GitHub]<br/>currículo, personas, roteiros,<br/>revisões e publicações")]:::dados

    pipeline["<b>Pipeline de publicação</b><br/>[GitHub Actions + Python]<br/>valida, narra, mixa e publica"]:::conteiner
    gemini["<b>Gemini API</b><br/>[externo]"]:::externo

    audio[("<b>Áudios</b><br/>[GitHub Releases]<br/>MP3 de cada episódio")]:::dados
    site["<b>Site e feed</b><br/>[GitHub Pages]<br/>HTML estático e feed.xml"]:::conteiner
    votos[("<b>API de votos</b><br/>[Cloudflare Worker + D1]<br/>votos e recados")]:::dados

    apps["<b>Apps de podcast</b><br/>[externo]"]:::externo
    goat["<b>GoatCounter</b><br/>[externo]<br/>visitas, sem cookie"]:::externo
    indexnow["<b>IndexNow</b><br/>[externo]<br/>repassa ao Bing as URLs novas"]:::externo
    podcastindex["<b>Podcast Index</b><br/>[externo]<br/>diretório aberto de podcasts"]:::externo
    sherpa["<b>Release do sherpa-onnx</b><br/>[externo]<br/>modelo de voz, baixado<br/>e conferido por hash"]:::externo
    hf["<b>Hugging Face</b><br/>[externo]<br/>modelo do Whisper,<br/>na revisão fixa"]:::externo

    lucas -- "edita currículo,<br/>verifica referências" --> repo
    rotina <-- "pede revisão" --> revisor
    rotina -- "lê o contexto e<br/>commita o episódio" --> repo
    watchdog -. "observa commits" .-> repo
    repo -- "PR que muda o site dispara" --> capturar
    repo -- "PR que muda o site dispara" --> alvos
    capturar -- "artefato com as seções<br/>que mudaram" --> comentar
    comentar -- "imagens no branch prints<br/>e comentário no PR" --> repo
    lucas -. "gera o trailer<br/>de um episódio" .-> motion
    motion -- "lê roteiro, cenas<br/>e a identidade do site" --> repo
    motion -- "baixa o MP3" --> audio
    repo -- "push dispara;<br/>agendamento diário retoma<br/>quem aguarda a cota" --> pipeline
    lucas -. "dispara a regravação<br/>de um áudio" .-> pipeline
    lucas -. "dispara e ouve<br/>às cegas" .-> pronuncia
    pronuncia -- "narra cada variante" --> gemini
    pipeline -- "narra, transcreve e ouve<br/>para os QAs de texto e pronúncia" --> gemini
    pipeline -- "baixa o modelo do QA de voz<br/>(cache pelo SHA-256)" --> sherpa
    pipeline -- "baixa o Whisper do QA de texto<br/>(cache pela revisão)" --> hf
    pipeline -. "modo regravar do QA de voz:<br/>dispara a regravação" .-> pipeline
    pipeline -- "sobe o MP3" --> audio
    downloads -- "lê o download_count" --> audio
    downloads -- "CSV no branch metricas" --> repo
    pipeline -- "gera e publica" --> site
    pipeline -. "avisa as URLs que mudaram,<br/>sem bloquear" .-> indexnow
    indexnow -. "busca a chave e as páginas" .-> site
    pipeline -. "pede que releia o feed,<br/>sem bloquear" .-> podcastindex
    podcastindex -.-> site
    site -- "voto e recado" --> votos
    site -- "visitas" --> goat
    apps -- "leem o feed" --> site
    apps -- "baixam o MP3" --> audio
    ouvinte -- "ouve" --> apps
    ouvinte -- "navega" --> site
```

Lilás é IA (Claude), azul é código (GitHub Actions, site estático e o Pebamotion, que roda na máquina do Lucas), verde é onde os dados ficam e bege são serviços de terceiros. O único humano no desenho é o Lucas, que entra pelo repositório (currículo e referências), pelo retorno e, quando um áudio sai ruim, disparando a regravação no Actions ([ADR 0008](adr/0008-regravacao-em-dois-passos.md)). No modo `regravar` do QA de voz, o próprio Pipeline dispara a candidata quando a voz reprova; substituir continua com o Lucas ([ADR 0012](adr/0012-qa-de-voz.md)). Para divulgar um episódio, ele gera o trailer no Pebamotion ([ADR 0010](adr/0010-pebamotion.md)). O Lucas lê os recados pelo console do D1 ([votos.md](votos.md)), e o Pipeline registra o `publicacao.json` de volta no repositório. Depois de cada deploy, o Pipeline avisa o IndexNow das URLs que mudaram e pede ao Podcast Index que releia o feed. Toda segunda, o **Downloads** soma os downloads do MP3 no ar de cada episódio e guarda a série num CSV no branch `metricas`, fora do histórico do `main` ([pipeline.md](pipeline.md#downloads-dos-mp3)). O Lucas acompanha a indexação no Search Console e no Bing Webmaster Tools, que ficam fora do desenho porque não fazem parte da entrega ([pipeline.md](pipeline.md#entrar-no-índice-dos-buscadores)).

Nos PRs que mudam o visual do site, o **Capturar prints** roda o código do PR, inclusive de fork, só com leitura, e entrega um artefato; o **Comentar prints** roda com o código do `main`, valida esse artefato e só então escreve no branch `prints` e no PR ([ADR 0009](adr/0009-prints-automaticos-nos-prs.md)). No mesmo PR, o **Alvos de toque** gera o site e reprova se algum controle solto ficar abaixo de 44 × 44 px a 360 px de largura (`scripts/alvos.py`, #152). Ele roda à parte para uma reprovação não esconder os prints, já que o Comentar só roda quando o Capturar passa.

### Decisões que este desenho carrega

- **O repositório é a fonte da verdade.** O estado de cada episódio vem dos arquivos (`roteiro.json`, `revisoes/`, `publicacao.json`), não de um banco, e todo passo fica auditável no histórico ([ADR 0006](adr/0006-roteiro-por-rotina-claude.md)).
- **Julgamento separado de execução mecânica.** A IA escreve; o Actions não confia nela e valida de novo antes de gastar voz.
- **Divulgação fora da esteira.** O Pebamotion é uma ferramenta local: lê o roteiro, o áudio publicado e a identidade do site e devolve vídeos, sem tocar na publicação ([ADR 0010](adr/0010-pebamotion.md)).
- **Código de terceiros nunca roda com escrita.** Nos prints automáticos, o artefato é a fronteira de confiança entre o job que executa o PR e o job que escreve no repositório ([ADR 0009](adr/0009-prints-automaticos-nos-prs.md)).
- **Custo zero de hospedagem.** Pages, Releases, Actions e o plano gratuito da Cloudflare ([ADR 0002](adr/0002-hospedagem-pages-releases.md), [ADR 0007](adr/0007-votos-worker-d1.md)).
- **Único dado dinâmico fora do GitHub:** votos e recados. O site estático continua sem servidor.
