# Fluxo do episódio, do início ao fim

Como um episódio sai do currículo e chega ao app de podcast. As etapas da rotina estão detalhadas em [pipeline.md](pipeline.md); a divisão entre rotina e Actions, no [ADR 0006](adr/0006-roteiro-por-rotina-claude.md).

Há três tipos de ator, um por cor:

| Cor | Ator | Papel |
|---|---|---|
| Rosa | **Humano** (Lucas) | Decide o que ensinar, libera episódios e reage ao retorno. Nada sai sem referências que ele verificou. |
| Lilás | **IA** (Claude) | Julga e escreve: escolhe a notícia, escreve o roteiro, revisa e corrige. |
| Azul | **Código** (GitHub Actions) | Determinístico: valida, narra, monta e publica. Não confia na IA. |

```mermaid
flowchart TD
    classDef humano fill:#f2a7bf,stroke:#15110c,color:#15110c,stroke-width:2px
    classDef rotina fill:#cdb8ea,stroke:#15110c,color:#15110c
    classDef actions fill:#a9c8ec,stroke:#15110c,color:#15110c
    classDef saida fill:#f2c53d,stroke:#15110c,color:#15110c
    classDef falha fill:#f2a46b,stroke:#15110c,color:#15110c
    classDef fim fill:#efe4c8,stroke:#15110c,color:#15110c

    subgraph H0["0 · Lucas (humano): prepara"]
        curriculo["Monta o currículo<br/>sagas, episódios, personas e vozes"]:::humano
        referencias["Verifica as referências do episódio<br/>(<code>referencias_verificadas: true</code>)"]:::humano
    end

    inicio([Rotina noturna do Claude dispara]):::rotina

    subgraph R["1 · Rotina do Claude (IA): escreve"]
        aguardando{Algum roteiro aprovado<br/>ainda não publicado?}
        selecao["Seleção (<code>roteiro contexto</code>)<br/>próxima saga da fila, pré-requisitos publicados,<br/>referências verificadas"]
        elegivel{Há episódio elegível?}
        noticia["Notícia: busca em 7 → 30 → 60 dias<br/>juiz dá nota de relevância; notícia já usada não vale"]
        relevante{Achou notícia<br/>acima da nota mínima?}
        hipotetico[Cenário hipotético,<br/>dito como tal no áudio]
        roteiro["Roteiro: diálogo apresentador × expert<br/>abertura, problema, solução ingênua,<br/>desconstrução, trade-offs, desafio"]
        revisao["Revisão N: subagente novo, sem contexto,<br/>revisa cada afirmação pelo que sabe<br/>e, na dúvida, com busca"]
        aprovado{Aprovado?}
        limite{Ainda cabe outra revisão?}
        correcao[Corrige só as falas apontadas]
        validar_local{"<code>roteiro validar</code><br/>formato ok? cabe no teto<br/>de requisições ao TTS?"}
        commit["Commit de <code>episodios/&lt;id&gt;/</code><br/>e push na main"]
        nada([Nada a escrever hoje]):::fim
        reprovado_rotina([Commit da tentativa reprovada:<br/>o episódio não sai hoje]):::falha
    end

    subgraph A["2 · GitHub Actions (código): gera e publica"]
        validar_ci{Valida de novo,<br/>com o teto de requisições:<br/>não confia na rotina}
        pronuncia[Aplica o dicionário de pronúncia]
        tts["Voz no Gemini TTS<br/>até 2 vozes por requisição"]
        erro_tts{Erro do Gemini?}
        retry[429 por minuto / 5xx / timeout:<br/>espera e tenta de novo]
        espera["Sem cota ou fora do ar: não publica<br/>e não vai para o Kokoro. Grava<br/><code>aguardando_cota.json</code> com o motivo,<br/>abre issue incidente e o site<br/>avisa que sai em breve"]
        agendado([Agendamento 08:15 UTC,<br/>depois da renovação da cota:<br/>só roda se houver episódio<br/>aguardando o Gemini])
        mix["Apara o silêncio nas bordas dos blocos,<br/>nivela a vinheta pela fala, mixa,<br/>ganho único e limitador de pico → MP3"]
        release[Sobe o MP3 no GitHub Releases]
        registro["Grava <code>publicacao.json</code><br/>e commita"]
        qa{"QA do áudio: pico real, loudness,<br/>música × fala, pausa entre blocos.<br/>Passou?"}
        incidente(["Issue incidente do episódio<br/>(Áudio do &lt;id&gt; fora do padrão)<br/>reprovar de novo só comenta"]):::falha
        qa_texto{"QA de texto: dois Gemini<br/>e o Whisper transcrevem<br/>a fala. Divergência do<br/>roteiro nos três?"}
        incidente_texto(["Issue incidente do episódio<br/>(Texto do &lt;id&gt; diverge do roteiro)<br/>o Lucas ouve e fecha"]):::falha
        qa_pronuncia{"QA de pronúncia: dois modelos<br/>julgam os termos do dicionário.<br/>Erro marcado pelos dois?"}
        incidente_pronuncia(["Issue incidente do episódio<br/>(Pronúncia do &lt;id&gt; diverge do dicionário)<br/>o Lucas ouve e fecha"]):::falha
        qa_voz{"QA de voz: timbre por bloco,<br/>contra a referência e vozes<br/>confundíveis. Reprovou?"}
        incidente_voz(["Issue incidente do episódio<br/>(Voz do &lt;id&gt; fora do padrão)<br/>reprovar de novo só comenta"]):::falha
        disparo["Modo regravar: dispara o<br/>regravar.yml uma vez, se ninguém<br/>aguarda a cota e só este saiu"]
        feed["Gera feed.xml e o site,<br/>com uma página por episódio"]
        pages[Publica no GitHub Pages;<br/>se o GitHub não achar o pacote,<br/>tenta de novo depois de 60 s]
        indexnow["Avisa o IndexNow das URLs<br/>que mudaram e pede ao Podcast Index<br/>que releia o feed; falha só vira aviso"]
        issue(["Issue do episódio<br/>(Roteiro reprovado: &lt;id&gt;)<br/>reprovar de novo só comenta"]):::falha
        avisos(["Issue do episódio<br/>(Avisos na publicação do &lt;id&gt;):<br/>sem vinheta, QA do áudio que não rodou,<br/>issue da cota que não abriu ou fechou.<br/>Novo aviso só comenta"]):::falha
    end
    app([App de podcast baixa o episódio]):::saida
    site([Site mostra o episódio,<br/>com voto e recado]):::saida

    subgraph H1["3 · Lucas (humano): acompanha"]
        triagem["Lê a issue, corrige a causa<br/>e republica se preciso"]:::humano
        ouvir["Ouve o episódio e, se o áudio<br/>saiu ruim, dispara a regravação"]:::humano
        retorno["Lê votos e recados<br/>e ajusta o currículo"]:::humano
    end

    curriculo --> referencias
    referencias -. "libera para a fila" .-> selecao
    inicio --> aguardando
    aguardando -- sim --> nada
    aguardando -- não --> selecao --> elegivel
    elegivel -- não --> nada
    elegivel -- sim --> noticia --> relevante
    relevante -- sim --> roteiro
    relevante -- "não, nas 3 janelas" --> hipotetico --> roteiro
    roteiro --> revisao --> aprovado
    aprovado -- não --> limite
    limite -- sim --> correcao --> revisao
    limite -- não --> reprovado_rotina
    aprovado -- sim --> validar_local
    validar_local -- "não, e cabe revisão" --> correcao
    validar_local -- sim --> commit

    commit -- "push dispara publicar.yml" --> validar_ci
    reprovado_rotina -- push --> validar_ci
    agendado --> validar_ci
    validar_ci -- reprovado --> issue
    validar_ci -- ok --> pronuncia --> tts --> erro_tts
    erro_tts -- não --> mix
    erro_tts -- "429 por minuto /<br/>5xx / timeout" --> retry --> tts
    erro_tts -- "4xx do pedido" --> issue
    erro_tts -- "cota esgotada, 401 / 402 / 403<br/>ou tentativas esgotadas" --> espera
    espera --> feed
    espera -. "no dia seguinte" .-> agendado
    mix --> release --> registro --> qa
    registro -. "aviso" .-> avisos
    avisos --> triagem
    qa -- "passando ou não,<br/>publica" --> qa_texto
    qa_texto -- "com ou sem divergência,<br/>e mesmo se não rodar" --> qa_pronuncia
    qa_texto -. sim .-> incidente_texto
    incidente_texto --> ouvir
    qa_pronuncia -- "com ou sem erro,<br/>e mesmo se não rodar" --> qa_voz
    qa_pronuncia -. sim .-> incidente_pronuncia
    incidente_pronuncia --> ouvir
    qa_voz -- "passando ou não,<br/>e mesmo se não rodar" --> feed
    qa_voz -. "sim" .-> incidente_voz
    qa_voz -. "não: fecha a issue<br/>de voz do episódio" .-> incidente_voz
    qa_voz -. "sim, no modo regravar" .-> disparo
    disparo -. "regravar.yml: candidata;<br/>o laudo de voz dela<br/>comenta na issue" .-> release
    incidente_voz --> ouvir
    qa -. "não" .-> incidente
    qa -. "sim: fecha a issue<br/>de áudio do episódio" .-> incidente
    feed --> pages
    pages --> app
    pages -.-> indexnow
    pages --> site
    pages -. "fecha a issue de<br/>reprovação do episódio" .-> issue
    issue --> triagem
    incidente --> ouvir
    site --> retorno
    app --> ouvir
    ouvir -. "regravar.yml: candidata,<br/>depois substituir" .-> release

    class aguardando,selecao,elegivel,noticia,relevante,hipotetico,roteiro,revisao,aprovado,limite,correcao,validar_local,commit rotina
    class validar_ci,pronuncia,tts,erro_tts,retry,espera,agendado,mix,release,registro,qa,qa_texto,qa_pronuncia,qa_voz,disparo,feed,pages,indexnow actions
```

## Dupla de experts

Num episódio com duas experts (os especiais), a validação compara as impressões de referência do QA de voz de cada par, com a mesma conta e o mesmo limite dele (`qa_voz.limites.vozes_confundiveis_max`), e reprova a dupla que soa parecida demais: "Camila e Helena soam parecidas demais para o mesmo episódio: 0,78 (máx. 0,61). Escolha outra dupla." Uma expert sem impressão (estreia) não barra. Num episódio de saga, com uma expert só, nada muda (#40).

## Teto de requisições ao TTS

A validação, na rotina e de novo no Actions, conta quantas requisições o roteiro vai custar ao Gemini, com a pronúncia aplicada e o mesmo agrupamento em blocos do TTS, e reprova acima de `tts.gemini.max_requisicoes_por_episodio` (6 no free tier). Um roteiro que custe mais do que a cota livre do dia nunca sairia: a cota acabaria no meio, os blocos se perderiam e ele recomeçaria do zero no dia seguinte, travando a fila. A mensagem diz quantas requisições deram, o teto e quantos blocos fecharam por causa de uma terceira voz ([ADR 0013](adr/0013-formato-com-tres-vozes.md)).

## QA do áudio

Depois de subir o MP3, o código mede o áudio montado, sem ouvir ([pipeline.md](pipeline.md#qa-do-áudio)):

| Medida | Limite |
|---|---|
| Pico real | ≤ −1,0 dBTP |
| Loudness integrada | −16 LUFS ± 1 |
| Música (abertura e encerramento) | loudness não passa a da fala |
| Pausa na troca de blocos | ≤ 0,6 s |

As quatro medidas, com aprovado ou reprovado, vão para o resumo da execução no Actions. **O QA não segura a publicação**: o ritmo diário pesa mais. Se alguma medida reprovar, o episódio sai assim mesmo e abre uma issue `incidente` com as medidas, uma por episódio (reprovar de novo só comenta). Ela fecha sozinha quando o áudio daquele episódio passar no QA, por exemplo depois de uma regravação substituída. Os limites ficam em `audio.qualidade`, em `config/pipeline.yaml`.

## QA de texto

Depois do QA do áudio, dois Gemini e o Whisper transcrevem a fala do MP3 e o código compara cada transcrição com o roteiro, palavra por palavra. Só conta a divergência que os três ouviram no mesmo trecho: os dois Gemini, da mesma família, erram juntos, e o Whisper, de outra família e rodando no próprio runner, sem cota, é o portão ([ADR 0015](adr/0015-whisper-portao-do-qa-de-texto.md)). Em modo aviso: abre a issue `incidente` "Texto do &lt;id&gt; diverge do roteiro" e nunca segura a publicação. Se qualquer um dos três falhar, inclusive o Whisper, o QA de texto não roda: vai para o resumo e para um aviso no log, sem issue, e não volta a confirmar só com os dois Gemini ([pipeline.md](pipeline.md#qa-de-texto)).

## QA de voz

Depois do QA de pronúncia, o código separa os turnos de cada persona pelo roteiro e mede o timbre de cada uma com um modelo de voz em ONNX ([ADR 0012](adr/0012-qa-de-voz.md), [pipeline.md](pipeline.md#qa-de-voz)). Ele confere:

- se cada persona é a mesma voz em todos os blocos;
- se cada persona soa como nos episódios anteriores, pela impressão de voz de referência;
- se o Davi e a convidada não soam como a mesma voz.

Reprovou: abre a issue `incidente` "Voz do &lt;id&gt; fora do padrão". Reprovar de novo só comenta, e a issue fecha sozinha quando a voz do episódio passa.

No modo `regravar` (`qa_voz.modo`, desligado até o fim da calibração), a voz reprovada também dispara o `regravar.yml`, no máximo uma vez. O disparo só acontece se a execução publicou um episódio só e nenhum ficou aguardando a cota. Nunca segura a publicação.

## QA de pronúncia

Depois do QA de texto, os mesmos dois modelos ouvem a fala e julgam cada termo do dicionário de pronúncia que tem instrução e aparece no roteiro, como o "Pebacast" com E aberto. O QA de texto não vê esse erro: o termo dito errado vira o mesmo texto. Só conta o erro que os dois modelos marcam na mesma janela. O laudo mostra, mesmo aprovado, quantas vezes cada modelo ouviu o termo. Em modo aviso: abre a issue `incidente` "Pronúncia do &lt;id&gt; diverge do dicionário" e nunca segura a publicação ([pipeline.md](pipeline.md#qa-de-pronúncia)).

## Gemini sem cota ou fora do ar

No free tier, o Gemini TTS aceita 10 requisições por dia, e um episódio usa de 4 a 5. Se a cota do dia acabar, ou o Gemini falhar por outro motivo depois das tentativas, o episódio **não** vai para o Kokoro ([ADR 0011](adr/0011-cota-esgotada-espera.md), [ADR 0014](adr/0014-falha-do-gemini-espera.md)): voz ruim fica para sempre no feed, e um dia de atraso some no dia seguinte. Ele ganha um `aguardando_cota.json` com o motivo e o erro, a issue `incidente` "Cota do Gemini esgotada: &lt;id&gt; aguardando" ou "Gemini indisponível: &lt;id&gt; aguardando" é aberta e o card "Próximo" do site avisa que houve um problema interno e que o episódio sai em breve. O `publicar.yml` agendado às 08:15 UTC (5h15 em Natal), depois da renovação, tenta de novo. Quando o episódio sai, o arquivo é apagado e a issue fecha. Enquanto ele aguarda, a rotina não escreve outro roteiro, então a fila inteira anda um dia.

## Fora do caminho principal

- **Watchdog** (`watchdog.yml`, a cada 6 h): abre uma issue se a rotina passar 36 h sem commitar roteiro, e fecha quando ela volta.
- **Regravação** (`regravar.yml`, manual): quando o Lucas ouve e o áudio saiu ruim, narra o mesmo roteiro de novo como candidata, com o QA do áudio e os laudos de pronúncia e de voz no resumo da execução (o de voz também comenta na issue de voz aberta: "aprovada: ouça e substitua" ou "também reprovou; a próxima regravação é manual"); se ficar melhor, ele manda substituir e o episódio troca de áudio sem mudar URL, GUID nem data, e o áudio que sai do ar fica no release como `pebacast-<id>-anterior.mp3` ([ADR 0008](adr/0008-regravacao-em-dois-passos.md)). Se a candidata substituída passou no QA, as issues de incidente de áudio e de voz do episódio fecham sozinhas. No modo `regravar` do QA de voz, a publicação dispara o passo da candidata sozinha ([ADR 0012](adr/0012-qa-de-voz.md)); substituir continua manual.
- **Site e feed** também são regenerados quando muda o site, o currículo ou a configuração (`site.yml`), sem gerar áudio. Os três workflows que publicam no Pages (`publicar.yml`, `site.yml` e `regravar.yml`) dividem uma fila e geram o site a partir do `main` de quando rodam, nunca de um commit anterior: o `site.yml` faz checkout da ponta do branch, e os outros dois regeneram o site depois do `git pull --rebase`. Assim, um deploy que esperou na fila não apaga um episódio publicado enquanto ele esperava, e um episódio publicado não desfaz o que mudou no site durante a síntese. Depois do deploy, os dois workflows avisam o IndexNow das URLs que mudaram, para o Bing indexar logo, e pedem ao Podcast Index que releia o feed, para o episódio novo e qualquer mudança de nome ou capa aparecerem em minutos nos apps que leem o índice dele. Isso nunca bloqueia a publicação ([pipeline.md](pipeline.md#entrar-no-índice-dos-buscadores)).
- **Downloads** (`downloads.yml`, toda segunda e sob demanda): soma os downloads do MP3 no ar de cada episódio nos releases e acrescenta as linhas da semana no branch órfão `metricas`. Só lê o que já foi publicado e nunca mexe no `main` ([pipeline.md](pipeline.md#downloads-dos-mp3)).
- **Votos e recados** vivem fora do GitHub, num Worker da Cloudflare com D1 ([votos.md](votos.md)).
- **Trailer** (`scripts/pebamotion.py`, manual e local): depois de publicado, o Lucas pode gerar um trailer animado do episódio com recortes literais da voz, nos formatos 9:16 e 16:9 ([pebamotion](../pebamotion/README.md), [ADR 0010](adr/0010-pebamotion.md)).
