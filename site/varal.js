// Varal da seção de sagas: uma corda só por fileira, e o card sob o mouse desce puxando a corda.
// Sem JS fica o varal desenhado por card no CSS (.saga::before); este arquivo só enriquece.
(() => {
  const VARAL = { puxao: 10, rigidez: 0.22, inercia: 0.64, eco: 0.1, folga: 3, clique: 6 };
  const PASSO = 1 / 60;
  const ALTURA_DA_CORDA = -19.5;
  const PRENDEDORES = [0.18, 0.82];
  const LARGURA_DO_PRENDEDOR = 16;
  const REPOUSO = 0.03;

  const varal = document.querySelector(".varal");
  const lista = varal?.querySelector(".sagas");
  if (!lista) return;

  const reduzir = matchMedia("(prefers-reduced-motion: reduce)");
  const cards = [...lista.children];
  const puxavel = cards.map((card) => card.classList.contains("saga--ativa"));
  // O giro de cada folha vem do CSS (nth-child) e é lido antes de qualquer estilo inline.
  const giroBase = cards.map((card) => parseFloat(getComputedStyle(card).rotate) || 0);

  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "varal__corda");
  svg.setAttribute("aria-hidden", "true");
  varal.prepend(svg);
  varal.classList.add("varal--vivo");

  let largura = 0, fileiras = [], retangulos = [];
  const ponteiro = { card: -1, pressionado: false };
  let foco = -1, ativoAnterior = -1, frente = -1;
  let quadro = 0, ultimoInstante = 0, acumulado = 0;

  const ativo = () => (ponteiro.card >= 0 ? ponteiro.card : foco);

  const medir = () => {
    largura = varal.clientWidth;
    svg.setAttribute("viewBox", `0 0 ${largura} ${varal.clientHeight}`);
    // offsetLeft/offsetTop ignoram transform: a medida é sempre a da folha parada.
    retangulos = cards.map((card) => ({ x: card.offsetLeft, y: card.offsetTop, w: card.offsetWidth, h: card.offsetHeight }));
    const anteriores = new Map(fileiras.flatMap((f) => f.pontos).map((p) => [p.chave, p]));
    const porTopo = new Map();
    retangulos.forEach((r, i) => {
      const topo = Math.round(r.y);
      porTopo.set(topo, [...(porTopo.get(topo) || []), i]);
    });
    fileiras = [...porTopo].map(([topo, indices]) => ({
      y: topo + ALTURA_DA_CORDA,
      pontos: indices.flatMap((i) => {
        const r = retangulos[i], centro = r.x + r.w / 2, seno = Math.sin((giroBase[i] * Math.PI) / 180);
        return PRENDEDORES.map((fracao, lado) => {
          const x = r.x + fracao * (r.w - LARGURA_DO_PRENDEDOR) + LARGURA_DO_PRENDEDOR / 2, chave = `${i}-${lado}`;
          const antes = anteriores.get(chave);
          return { chave, card: i, x, repouso: (x - centro) * seno, s: antes?.s || 0, v: antes?.v || 0 };
        });
      }),
    }));
  };

  const alvo = () => {
    const i = ativo();
    if (i < 0 || !puxavel[i] || reduzir.matches) return { card: -1, puxao: 0 };
    return { card: i, puxao: VARAL.puxao + (ponteiro.card === i && ponteiro.pressionado ? VARAL.clique : 0) };
  };

  const curva = (a, b) => {
    const meio = (a.x + b.x) / 2, barriga = VARAL.folga * Math.min(1.6, (b.x - a.x) / 110);
    return ` Q${meio.toFixed(1)} ${((a.y + b.y) / 2 + barriga).toFixed(2)} ${b.x.toFixed(1)} ${b.y.toFixed(2)}`;
  };

  const desenhar = () => {
    svg.innerHTML = fileiras.map(({ y, pontos }) => {
      const nos = [{ x: 0, y, card: -1 }, ...pontos.map((p) => ({ x: p.x, y: y + p.repouso + p.s, card: p.card })), { x: largura, y, card: -2 }];
      let d = `M0 ${y}`;
      for (let j = 1; j < nos.length; j++) {
        const a = nos[j - 1], b = nos[j];
        d += a.card === b.card ? ` L${b.x.toFixed(1)} ${b.y.toFixed(2)}` : curva(a, b);
      }
      return `<path d="${d}"/>`;
    }).join("");
    fileiras.forEach(({ pontos }) => {
      for (let j = 0; j < pontos.length; j += 2) {
        const card = cards[pontos[j].card], descida = (pontos[j].s + pontos[j + 1].s) / 2;
        card.style.translate = descida ? `0 ${descida.toFixed(2)}px` : "";
        card.style.setProperty("--puxao", `${descida.toFixed(2)}px`);
      }
    });
  };

  // Uma folha pendurada não sobe: a mola nunca passa do repouso para cima.
  const integrar = ({ card, puxao }) => {
    let mexendo = false;
    fileiras.forEach(({ pontos }) => pontos.forEach((p) => {
      const destino = p.card === card ? puxao : 0;
      p.v = (p.v + VARAL.rigidez * (destino - p.s)) * VARAL.inercia;
      p.s += p.v;
      if (p.s < 0) { p.s = 0; p.v = Math.max(0, p.v); }
      if (Math.abs(destino - p.s) > REPOUSO || Math.abs(p.v) > REPOUSO) mexendo = true;
      else { p.s = destino; p.v = 0; }
    }));
    return mexendo;
  };

  // Passo fixo: a mola dura o mesmo numa tela de 60 Hz ou de 120 Hz.
  const animar = (instante) => {
    acumulado += ultimoInstante ? Math.min(0.1, (instante - ultimoInstante) / 1000) : PASSO;
    ultimoInstante = instante;
    const destino = alvo();
    let mexendo = true;
    while (acumulado >= PASSO) { acumulado -= PASSO; mexendo = integrar(destino); }
    desenhar();
    if (ativo() >= 0) frente = ativo(); else if (!mexendo) frente = -1;
    cards.forEach((c, i) => c.toggleAttribute("data-frente", i === frente));
    if (mexendo) quadro = requestAnimationFrame(animar);
    else { quadro = 0; ultimoInstante = 0; acumulado = 0; }
  };

  const acordar = () => { if (!quadro) quadro = requestAnimationFrame(animar); };

  // Um tranco único nos vizinhos da fileira, na entrada e na saída: a corda chacoalha e para.
  const ecoar = (i) => {
    if (i < 0 || !puxavel[i] || reduzir.matches) return;
    const fileira = fileiras.find((f) => f.pontos.some((p) => p.card === i));
    if (!fileira) return;
    const ordem = [...new Set(fileira.pontos.map((p) => p.card))], posicao = ordem.indexOf(i);
    const vizinhos = [ordem[posicao - 1], ordem[posicao + 1]];
    fileira.pontos.forEach((p) => { if (vizinhos.includes(p.card)) p.v += VARAL.eco * VARAL.puxao; });
  };

  const atualizar = () => {
    const i = ativo();
    if (i !== ativoAnterior) { ecoar(ativoAnterior); ecoar(i); ativoAnterior = i; }
    cards.forEach((c, j) => c.toggleAttribute("data-puxado", j === i && puxavel[j]));
    acordar();
  };

  const zerar = () => {
    cancelAnimationFrame(quadro);
    quadro = 0; ultimoInstante = 0; acumulado = 0; frente = -1;
    fileiras.forEach((f) => f.pontos.forEach((p) => { p.s = 0; p.v = 0; }));
    cards.forEach((c) => c.removeAttribute("data-frente"));
    desenhar();
  };

  // O "hover" é decidido aqui, contra a folha parada: quando ela desce, o mouse continua dentro e a borda não pisca.
  const localizar = (evento) => {
    if (evento.pointerType !== "mouse") return;
    const caixa = varal.getBoundingClientRect(), x = evento.clientX - caixa.left, y = evento.clientY - caixa.top;
    ponteiro.card = retangulos.findIndex((r) => x >= r.x && x <= r.x + r.w && y >= r.y && y <= r.y + r.h + VARAL.puxao);
    atualizar();
  };
  const soltar = () => { ponteiro.pressionado = false; atualizar(); };

  varal.addEventListener("pointermove", localizar);
  varal.addEventListener("pointerdown", (evento) => {
    if (evento.pointerType !== "mouse" || evento.button !== 0) return;
    ponteiro.pressionado = true;
    localizar(evento);
  });
  varal.addEventListener("pointerup", soltar);
  varal.addEventListener("pointercancel", soltar);
  varal.addEventListener("pointerleave", () => { ponteiro.card = -1; ponteiro.pressionado = false; atualizar(); });
  // Só o foco de teclado puxa: o foco que o clique dá ao link não pode roubar o estado do mouse.
  lista.addEventListener("focusin", (evento) => {
    if (!evento.target.matches(":focus-visible")) return;
    foco = cards.indexOf(evento.target.closest(".saga"));
    atualizar();
  });
  lista.addEventListener("focusout", () => { foco = -1; atualizar(); });
  reduzir.addEventListener("change", () => { if (reduzir.matches) zerar(); });
  addEventListener("pageshow", (evento) => {
    if (!evento.persisted) return;
    ponteiro.card = -1; foco = -1; ativoAnterior = -1;
    zerar();
  });

  new ResizeObserver(() => { medir(); desenhar(); }).observe(varal);
  document.fonts?.ready.then(() => { medir(); desenhar(); });
})();
