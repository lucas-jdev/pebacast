# 0015. Whisper como portão do QA de texto

- Status: Aceito
- Data: 2026-12-05
- Contexto: passo 1 da #70, aprovado pelo Lucas em 05/12 (#177)

## Contexto

O QA de texto (#69) transcreve a fala do MP3 publicado com dois Gemini (`gemini-3.6-flash` e `gemini-3.5-flash`) e abre a issue `incidente` "Texto do &lt;id&gt; diverge do roteiro" quando os dois divergem do roteiro no mesmo trecho. A ideia era que dois modelos errando no mesmo lugar fossem sinal de erro do TTS, e não da transcrição.

A calibração da #70 (27/11) triou os 6 incidentes dos 7 primeiros episódios com o Whisper `small`, de outra família, rodado à mão:

- nenhuma linha com erro que mudasse o sentido;
- 28 linhas foram alarme falso que o Whisper ouviu como o roteiro, 12 delas no sw-004, onde os dois Gemini ouviram "Nygard" no lugar de "nodewright";
- o resto já sumia com as regras de ruído (#133, #143) ou era inofensivo.

Os dois Gemini são da mesma família e erram juntos, então a confirmação por dois não separa erro real de ruído. Com essa precisão, os incidentes se acumulam sem fechar, e a regeneração automática (passo 2 da #70) gastaria cota do TTS em quase todo episódio sem corrigir nada.

## Decisão

**O Whisper entra como terceiro transcritor, e uma divergência só conta se os três a ouvirem.**

- `WhisperTranscritor` segue o mesmo protocolo `Transcritor` dos Gemini e recebe as mesmas janelas de até 5 min, cortadas na troca de bloco.
- O alinhamento por trecho que já existia (`divergencias`, `confirmadas`, `_juntar`) passa a aceitar N transcrições: para cada divergência da primeira, cada outra precisa ter uma divergência que caia no mesmo trecho do roteiro. Não há um segundo caminho de comparação.
- A tabela do laudo, no resumo e na issue, ganha a coluna `whisper-small`.

**Roda local, no runner do `publicar`, sem cota.**

- `faster-whisper` com o modelo `small` em int8, na CPU, com `language="pt"`. Medido na #70: 0,3× o tempo real em 2 núcleos, cerca de 5 min num episódio de 16 min.
- O MP3 de cada janela é decodificado pelo ffmpeg para PCM mono a 16 kHz, e não pelo PyAV do faster-whisper: o `av` 19, que o pip resolve hoje, não aceita mais um argumento que o `faster-whisper` 1.2.1 passa, e o decode quebrava. O ffmpeg já é dependência da esteira.
- Os Gemini transcrevem antes do Whisper. Eles dão 503 com mais frequência, e falhar antes poupa os minutos do Whisper.

**Dependência opcional, fixada e com cache.**

- Extra `qa-texto` no `pyproject.toml`, com `faster-whisper==1.2.1`, a mesma versão do extra `motion` (Pebamotion). Só o job `publicar` do `publicar.yml` instala. O import é preguiçoso, e os testes injetam o transcritor, então o job de testes roda sem o extra.
- O modelo vem do repositório `Systran/faster-whisper-small` no Hugging Face, na revisão fixa de `qualidade_texto.whisper.revisao`. Trocar o modelo, a revisão ou a versão do `faster-whisper` é PR, como no QA de voz ([ADR 0012](0012-qa-de-voz.md)).
- O `actions/cache` guarda `~/.cache/huggingface/hub` com a chave `whisper-<modelo>-<revisão>`, para não baixar os cerca de 460 MB a cada publicação.

**Falha do Whisper segue a regra dos Gemini: o QA de texto não roda.**

- Extra ausente, download que falha, áudio que não decodifica ou transcrição abaixo da `cobertura_minima` (85%) viram "QA de texto não rodou" no resumo e um `::warning::`. Não entram nos avisos, não abrem nem comentam issue e não seguram a publicação.
- Não há volta para os dois Gemini sozinhos. Seria abrir de novo os alarmes falsos que o portão existe para cortar, justamente no dia em que algo já quebrou.

**A config desliga o portão.** Sem `qualidade_texto.whisper`, o QA volta a confirmar só com os dois Gemini. É a saída se o Whisper ficar caro ou instável, sem reverter código.

## Alternativas descartadas

- **Segundo par de ouvidos só na triagem**, com o Whisper rodado à mão pelo Lucas, como na calibração. Não muda a esteira, mas os incidentes continuam abrindo e o custo de triar continua com ele.
- **Trocar um dos Gemini pelo Whisper**, ficando com dois transcritores. Corta o mesmo ruído com uma requisição a menos por janela, mas tira o único transcritor que a calibração já tinha e mudaria duas coisas ao mesmo tempo antes do passo 2. Fica para depois dos 10 episódios, se os números mostrarem que o segundo Gemini não acrescenta nada.
- **Whisper maior (`medium`, `large-v3`).** Ouve melhor, mas tem de 3 a 6 vezes os parâmetros do `small`, e o tempo na CPU do runner cresce junto. O `small` já ouviu certo onde os Gemini erraram.
- **Fixar o `av` numa versão antiga** para o decode do faster-whisper voltar a funcionar. Seria uma dependência transitiva presa a uma API antiga; o ffmpeg já está no job.

## Consequências

Positivas:

- A issue de texto só abre quando três modelos, de duas famílias, ouvem a mesma divergência. Na calibração, isso tiraria as 28 linhas de alarme falso. No in-004 (#176), de depois da calibração, o Whisper rodado sobre o MP3 publicado confirmaria 4 das 10 linhas.
- O passo 2 da #70 passa a ter um portão confiável para decidir quando gastar cota regerando.
- Nenhuma requisição a mais ao Gemini.

Negativas:

- O job `publicar` fica de 5 a 9 min mais lento por episódio (0,3× a 0,55× o tempo real, conforme a máquina), mais uns segundos para instalar o extra e restaurar o cache.
- Um erro real que o Whisper não ouça deixa de ser avisado (falso negativo). Na calibração, nenhum dos 6 incidentes tinha erro que mudasse o sentido.
- Mais um serviço externo: o Hugging Face, de onde o modelo é baixado quando o cache falta. Se ele sumir ou mudar, o QA de texto não roda, e nada é segurado.

## Quando revisar

Depois de uns 10 episódios com o portão, antes do passo 2 da #70. Se o Lucas achar, ouvindo o episódio, um erro do TTS que os Gemini pegaram e o Whisper descartou, o portão está cortando demais. Se os incidentes que sobrarem ainda forem quase todos alarme falso, o problema não é a família do modelo, e o passo 2 precisa de outro critério.
