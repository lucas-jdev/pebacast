# 0013. Especial com três vozes em conversa livre numa chave paga, e teto de requisições ao TTS na validação

- Status: Aceito
- Data: 2026-11-28
- Complementa: [ADR 0011](0011-cota-esgotada-espera.md)

## Contexto

O Gemini aceita no máximo duas vozes por requisição (`MAX_FALANTES_POR_REQUISICAO = 2`), e o agrupamento em blocos fecha o bloco sempre que entra uma terceira voz. Numa conversa a três, isso acontece a cada duas ou três falas: o especial do Prumo (Davi, Helena e Beatriz, 16.278 caracteres) deu **35 requisições**, contra 4 ou 5 de um episódio de saga.

No free tier (10 requisições por dia), o especial nunca sai. O TTS não guarda os blocos já sintetizados: quando a cota acaba no meio, tudo se perde, o episódio espera a renovação (ADR 0011) e recomeça do zero no dia seguinte. Qualquer roteiro que custe mais do que a cota livre do dia fica preso nesse loop, e trava a fila inteira, porque o episódio do dia não sai enquanto ele espera. Até aqui, nada no código impedia um roteiro assim de chegar ao TTS.

## Decisão

Decisão do Lucas, na lapidação da #39 (24/11).

1. **Especial com três vozes é conversa livre, em blocos curtos, numa chave paga só para especiais.** É um projeto Gemini separado, com faturamento ligado. A esteira diária continua no free tier, com a chave atual. Um especial custa centavos de dólar, e a conversa entre as experts não se perde. Ligar essa chave e publicar especiais é a #38.
2. **A validação do roteiro conta as requisições e reprova acima de um teto.** Ela aplica a pronúncia e roda o mesmo `agrupar_em_blocos` que o TTS usa (`podcast/tts/blocos.py`, sem I/O, importado pelo TTS, pelo QA de voz e pela validação). Se o agrupamento mudar, a validação muda junto. A mensagem diz quantas requisições deram, o teto e, quando é o caso, quantos blocos fecharam por causa de uma terceira voz, porque a rotina corrige o roteiro a partir dela.
3. **Tetos:**
   - **Free tier: 6 requisições por episódio** (`tts.gemini.max_requisicoes_por_episodio`). Os 19 episódios publicados até 28/11 dão 4 ou 5. Com o teto em 6, sobram 4 das 10 do dia para retentativa ou para uma regravação.
   - **Chave paga de especiais: 50 requisições.** Não é por cota, é proteção contra um roteiro ou um bug que dispare custo. Entra com a #38.

## Alternativas descartadas

- **Roteiro em atos com duas vozes**, incluindo um ato Helena × Beatriz sem o Davi. Caberia no free tier (6 a 8 requisições), mas engessa a conversa. Volta a valer se a chave paga sair.
- **Gravação por persona**, uma requisição por voz, cortada e intercalada. É o que o Kokoro já faz, fala isolada e sem contexto, pagando o preço do Gemini. Perde a prosódia de conversa, que é o motivo de usar o Gemini, e ainda exige alinhar cada fala dentro do áudio contínuo para cortar.
- **Só uma regra no prompt da rotina, sem checagem.** A IA pode ignorar, e o erro só apareceria com a cota estourada.
- **Guardar os blocos já sintetizados** e retomar depois de um 429 de cota. Resolveria o loop na raiz, mas pede cache, invalidação quando o roteiro muda e cuidado na regravação. Vira ideia própria se o teto não bastar.

## Consequências

Positivas:

- Um roteiro que travaria a fila é barrado antes do TTS, ainda na rotina, com uma mensagem que diz o que corrigir.
- A conta da validação é a do TTS: não existe uma cópia da lógica para divergir.

Negativas:

- A validação passa a carregar as personas e a pronúncia, além do roteiro.
- Blocos curtos variam mais de timbre (no especial, o Davi oscilou entre 114 e 155 Hz de um bloco para outro). Aceito: os QAs de texto e de voz rodam em modo aviso, e especial não publica sozinho, então o Lucas ouve antes.
- Duas chaves e um faturamento: o secret da chave paga não pode chegar à esteira diária. Quem separa os secrets por workflow é a #38.

## Quando revisar

Ao sair do free tier, quando o teto de 6 deixa de proteger a cota do dia, ou se um episódio de saga encostar no teto com frequência.
