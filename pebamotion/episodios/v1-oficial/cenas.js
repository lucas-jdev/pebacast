// Lançamento da primeira versão oficial, em 16:9, para passar numa apresentação.
// A voz do Davi é recorte literal de episódios publicados; a do Lucas é gravada para este vídeo.
// Toda palavra dita aparece na tipografia, então não há legenda à parte.

const { TOKENS: K, SAGAS, clamp, lerp, prog, E, pendulo, aleatorio, medir, esc } = PM;
const clipe = id => LINHA.clipes.find(c => c.id === id);
const P = (id, i) => clipe(id).palavras[i][1];
const F_ = (id, i) => clipe(id).palavras[i][2];
const ini = id => clipe(id).inicio;
const fimDe = id => clipe(id).fim;
const LARG = 1920, ALT = 1080;

const SIGLAS = { sw: 'software', sl: 'solucoes', si: 'sistemas', da: 'dados', in: 'infraestrutura', se: 'seguranca', co: 'corporativa' };
const sagaDe = ep => SAGAS[SIGLAS[ep.slice(0, 2)]];

// Os 50 episódios da beta, na ordem em que foram publicados.
const PUBLICADOS = ('sw-001 sw-002 sl-001 si-001 in-001 se-001 da-001 co-001 sw-003 sl-002 si-002 in-002 se-002 da-002 co-002 sw-004 sl-003 ' +
  'si-003 in-003 se-003 da-004 co-003 sw-005 sl-004 si-004 in-004 se-004 da-003 co-004 sw-006 sl-005 si-005 in-005 se-005 da-005 co-005 ' +
  'sw-007 sl-006 si-006 in-006 se-006 da-006 co-006 sw-008 sl-007 si-007 in-007 se-007 da-007 co-007').split(' ');

const PERSONAS = ['davi', 'helena', 'beatriz', 'rafael', 'camila', 'jorge', 'yasmin', 'otavio'];
const RETRATOS = Object.fromEntries(PERSONAS.map(nome => {
  const pedido = new XMLHttpRequest();
  pedido.open('GET', `../site/avatares/cartao/${nome}.svg`, false);
  pedido.send();
  const miolo = pedido.responseText.replace(/^[\s\S]*?<svg[^>]*>/, '').replace(/<\/svg>\s*$/, '').replace(/goiva-\d+/g, `goiva-${nome}`);
  return [nome, miolo];
}));

const FOTO = (() => {
  const pedido = new XMLHttpRequest();
  pedido.open('GET', '../site/criador.jpg', false);
  pedido.overrideMimeType('text/plain; charset=x-user-defined');
  pedido.send();
  return `data:image/jpeg;base64,${btoa(Array.from(pedido.responseText, l => String.fromCharCode(l.charCodeAt(0) & 255)).join(''))}`;
})();

// Um conceito de cada saga, os mesmos do slide "Quantos destes nomes você explicaria?".
const NOMES = [
  [['Conascência', 'software'], ['Modelo canônico', 'solucoes']],
  [['Nível de isolamento', 'sistemas'], ['Linhagem', 'dados']],
  [['Toil', 'infraestrutura'], ['STRIDE', 'seguranca'], ['Lei de Conway', 'corporativa']],
];

const T = {
  perdido: ini('d6'),
  queda: ini('l1') - 0.42,
  cinquenta: P('l1', 4),
  perguntando: P('l1', 6),
  aprendendo: ini('d7'),
  toca: ini('l2') - 0.3,
  beta: P('l2', 5),
  negativo: P('l2', 6) - 0.1,
  oficial: P('l2', 12),
  bora: ini('d8'),
  fim: LINHA.fim,
};

const FICHAS = [
  { id: 'd1', x: 64, y: 120, rot: -4, tam: 64, linhas: ['Pra ser sincero,', 'não sei.'] },
  { id: 'd2', x: 1250, y: 130, rot: 3, tam: 76, linhas: ['Também', 'não sei.'] },
  { id: 'd3', x: 1440, y: 760, rot: -5, tam: 72, linhas: ['Ah, sei lá.'] },
  { id: 'd4', x: 60, y: 750, rot: 5, tam: 84, linhas: ['Não sei.'] },
  { id: 'd5', x: 735, y: 58, rot: -3, tam: 96, linhas: ['Não sei.'] },
];

const IMPACTOS = [...FICHAS.map(f => ini(f.id)), P('d6', 4), P('l1', 3), T.cinquenta, P('l1', 12), T.beta, P('l2', 8), T.oficial];

// ---------------------------------------------------------------- peças

function retrato(nome, cx, cy, lado, { rot = 0, escala = 1, sombra = 14, borda = K.tinta } = {}) {
  return `<g transform="translate(${cx} ${cy}) rotate(${rot}) scale(${escala}) translate(${-lado / 2} ${-lado / 2})">
    ${sombra ? `<rect x="${sombra}" y="${sombra}" width="${lado}" height="${lado}" fill="${K.destaque}" stroke="${K.tinta}" stroke-width="3"/>` : ''}
    <svg width="${lado}" height="${lado}" viewBox="0 0 400 400">${RETRATOS[nome]}</svg>
    <rect width="${lado}" height="${lado}" fill="none" stroke="${borda}" stroke-width="5"/>
  </g>`;
}

// O retrato reage à fala: cresce na entrada de cada recorte e balança enquanto ele dura.
function reacao(t, ids) {
  let escala = 1, rot = 0;
  for (const id of ids) {
    const d = t - ini(id), dur = fimDe(id) - ini(id);
    if (d < 0 || d > dur + 0.4) continue;
    escala = 1 + 0.07 * Math.exp(-7 * d) + 0.012 * Math.abs(Math.sin(d * 13)) * (d < dur ? 1 : 0);
    rot = (ids.indexOf(id) % 2 ? 1 : -1) * 3.2 * Math.exp(-3.2 * d) * Math.cos(d * 9);
  }
  return { escala, rot };
}

function ficha(d, t, { dy = 0, giro = 0 } = {}) {
  const c = clipe(d.id), saga = sagaDe(c.episodio);
  if (t < c.inicio - 0.03) return '';
  const k = prog(t, c.inicio - 0.03, 0.2), s = 1 + 0.6 * Math.pow(1 - E.out(k), 2);
  const w = Math.max(...d.linhas.map(l => medir(l, d.tam))) + 72, h = d.linhas.length * d.tam * 1.08 + 92;
  const texto = d.linhas.map((l, i) => `<text x="36" y="${36 + d.tam * (0.86 + i * 1.08)}" font-family="${K.titulo}" font-size="${d.tam}" fill="${K.tinta}" filter="${PM.tinta()}">${esc(l)}</text>`).join('');
  const fonte = `<text x="38" y="${h - 24}" font-family="${K.texto}" font-weight="700" font-size="28" fill="${K.tinta}">${c.episodio.toUpperCase().replace('-', ' ')} · Davi</text>`;
  return `<g transform="translate(${d.x + w / 2} ${d.y + h / 2 + dy}) rotate(${d.rot + giro}) scale(${s}) translate(${-w / 2} ${-h / 2})" opacity="${clamp(k * 5)}">
    <rect x="11" y="11" width="${w}" height="${h}" fill="${K.tinta}"/>
    <rect width="${w}" height="${h}" fill="${saga.cor}" stroke="${K.tinta}" stroke-width="5"/><rect width="${w}" height="${h}" fill="url(#hachura)"/>
    ${texto}${fonte}</g>`;
}

function chip(nome, x, y, t, t0) {
  const k = E.back(prog(t, t0, 0.25));
  if (k <= 0) return '';
  const w = medir(nome, 34) + 48;
  return `<g transform="translate(${x} ${y}) scale(${k})"><rect x="5" y="5" width="${w}" height="56" fill="${K.tinta}"/>
    <rect width="${w}" height="56" fill="${K.destaque}" stroke="${K.tinta}" stroke-width="4"/>
    <text x="${w / 2}" y="40" text-anchor="middle" font-family="${K.titulo}" font-size="34" fill="${K.tinta}">${nome}</text></g>`;
}

// Quem fala aparece: a foto do Lucas entra carimbada e o anel responde a cada palavra dita.
function lucasFalando(x, y, raio, t, id, t0) {
  const k = E.back(prog(t, t0, 0.3));
  if (k <= 0) return '';
  const dita = clipe(id).palavras.filter(([, a]) => a <= t).pop();
  const pulso = dita && t < fimDe(id) + 0.3 ? Math.exp(-6 * (t - dita[1])) : 0;
  return `<g transform="translate(${x} ${y}) scale(${k})">
    <circle r="${raio + 9 + 13 * pulso}" fill="${K.destaque}" stroke="${K.tinta}" stroke-width="4"/>
    <clipPath id="recorte-lucas"><circle r="${raio}"/></clipPath>
    <image href="${FOTO}" x="${-raio}" y="${-raio}" width="${2 * raio}" height="${2 * raio}" preserveAspectRatio="xMidYMid slice" clip-path="url(#recorte-lucas)"/>
    <circle r="${raio}" fill="none" stroke="${K.tinta}" stroke-width="5"/></g>` + chip('LUCAS', x - raio - 40 - medir('LUCAS', 34) - 48, y - 84, t, t0 + 0.08);
}

function nomesNoVaral(t) {
  const abre = T.perguntando + 0.12, passo = (P('l1', 12) + 0.1 - abre) / 6, tam = 60, alto = 112, vao = 30;
  let n = 0, out = '';
  NOMES.forEach((linha, l) => {
    const larguras = linha.map(([nome]) => medir(nome, tam) + 60);
    let x = 1277 - (larguras.reduce((a, b) => a + b, 0) + vao * (linha.length - 1)) / 2;
    linha.forEach(([nome, saga], i) => {
      const w = larguras[i], t0 = abre + n * passo, vira = T.aprendendo + 0.06 + n * 0.06;
      if (t >= t0) {
        const k = prog(t, t0, 0.2), s = 1 + 0.5 * Math.pow(1 - E.out(k), 2), q = prog(t, vira, 0.22), dobra = Math.abs(Math.cos(Math.PI * q)) || 0.02;
        out += `<g transform="translate(${x + w / 2} ${574 + l * 148}) rotate(${(n % 2 ? 1 : -1) * 1.6 + pendulo(t - t0, 5, 1.3, 2.6)}) scale(${s} ${s * dobra})" opacity="${clamp(k * 5)}">
          <rect x="${-w / 2 + 9}" y="${-alto / 2 + 9}" width="${w}" height="${alto}" fill="${K.tinta}"/>
          <rect x="${-w / 2}" y="${-alto / 2}" width="${w}" height="${alto}" fill="${q > 0.5 ? K.destaque : SAGAS[saga].cor}" stroke="${K.tinta}" stroke-width="5"/>
          <text y="21" text-anchor="middle" font-family="${K.titulo}" font-size="${tam}" fill="${K.tinta}">${nome}</text></g>`;
      }
      x += w + vao; n += 1;
    });
  });
  return out;
}

function raios(cx, cy, t, cor, opacidade, n = 28) {
  let d = '';
  for (let i = 0; i < n; i++) {
    const a = (i / n) * 2 * Math.PI + t * 0.12, l = Math.PI / n * 0.5;
    d += `M${cx} ${cy}L${cx + 1500 * Math.cos(a - l)} ${cy + 1500 * Math.sin(a - l)}L${cx + 1500 * Math.cos(a + l)} ${cy + 1500 * Math.sin(a + l)}Z`;
  }
  return `<path d="${d}" fill="${cor}" opacity="${opacidade}"/>`;
}

const linhaDeTexto = (palavras, x, y, tam, t, opcoes = {}) => {
  const fonte = opcoes.fonte || K.titulo, peso = opcoes.peso || 400;
  const vao = medir(' ', tam, fonte, peso), total = palavras.reduce((s, [p]) => s + medir(p, tam, fonte, peso), 0) + vao * (palavras.length - 1);
  let cx = opcoes.centro ? x - total / 2 : x, out = '';
  for (const [p, quando] of palavras) {
    out += PM.carimbo(p, cx, y, tam, t, quando, { rot: 0, cor: opcoes.cor || K.tinta, fonte, peso, saida: opcoes.saida ?? null });
    cx += medir(p, tam, fonte, peso) + vao;
  }
  if (opcoes.sublinhar && t > opcoes.sublinhar) {
    const q = E.out(prog(t, opcoes.sublinhar, 0.35)), x0 = opcoes.centro ? x - total / 2 : x;
    out = `<rect x="${x0}" y="${y + tam * 0.12}" width="${total * q}" height="${tam * 0.15}" fill="${K.destaque}"/>` + out;
  }
  return out;
};
const dita = (id, de, ate) => clipe(id).palavras.slice(de, ate + 1).map(([p, a]) => [p, a]);

// ---------------------------------------------------------------- cena 1: a pilha de "não sei"
function cenaNaoSei(t) {
  const caindo = Math.max(0, t - T.queda);
  const congelado = t >= T.perdido && t < T.queda;
  const r = reacao(t, FICHAS.map(f => f.id));
  const vai = E.inOut(prog(t, T.queda, 0.55));
  const cx = lerp(960, 380, vai), cy = lerp(545, 520, vai), lado = lerp(500, 520, vai);
  const giro = congelado ? 9 * E.back(prog(t, T.perdido, 0.35)) : lerp(9, 0, vai) * (t >= T.queda ? 1 : 0);
  const fala = t >= T.aprendendo ? reacao(t, ['d7']) : { escala: 1 + 0.06 * (t > P('l1', 3) ? Math.exp(-6 * (t - P('l1', 3))) : 0), rot: 0 };
  const pilha = FICHAS.map((f, i) => {
    const d = Math.max(0, caindo - i * 0.03);
    return d > 1.1 ? '' : ficha(f, t, { dy: 2300 * d * d - 260 * d, giro: (i % 2 ? 1 : -1) * 42 * d });
  }).join('');
  let perdido = '';
  if (t >= T.perdido - 0.02 && t < T.queda + 0.9) {
    const dy = 2300 * caindo * caindo - 200 * caindo;
    perdido = `<g transform="translate(960 ${735 + dy}) rotate(${-2 + 20 * caindo})">
      <rect x="-452" y="-122" width="904" height="262" fill="${K.tinta}" stroke="${K.papel}" stroke-width="6"/>
      ${linhaDeTexto(dita('d6', 0, 3), 0, -40, 62, t, { centro: true, cor: K.papel })}
      ${linhaDeTexto(dita('d6', 4, 4), 0, 96, 150, t, { centro: true, cor: K.destaque })}</g>`;
  }
  return pilha + retrato('davi', cx, cy, lado, { rot: r.rot + giro + fala.rot, escala: r.escala * fala.escala }) + perdido;
}

// ---------------------------------------------------------------- cena 2: os 50 episódios no varal
function varais(t) {
  const abre = T.cinquenta - 0.02, passo = Math.max(0.012, (T.perguntando - abre) / 56);
  if (t < abre) return '';
  let out = '';
  for (let l = 0; l < 5; l++) out += PM.barbante(724, 506 + l * 94, 1830, 506 + l * 94, 14, 6, E.out(prog(t, abre + l * 0.05, 0.35)));
  PUBLICADOS.forEach((ep, i) => {
    const t0 = abre + 0.08 + i * passo;
    if (t < t0) return;
    const col = i % 10, lin = Math.floor(i / 10);
    const x = 776 + col * 110, y = 508 + lin * 94 + 13 * (1 - Math.pow((col - 4.5) / 5.5, 2));
    const vira = T.aprendendo + 0.06 + col * 0.035 + lin * 0.02;
    const q = prog(t, vira, 0.22), largura = Math.abs(Math.cos(Math.PI * q)) || 0.02;
    const sabe = q > 0.5;
    const balanco = pendulo(t - t0, 16, 1.3, 2.6) + (t > vira ? pendulo(t - vira, 9, 1.4, 2.4) : 0);
    out += `<g transform="translate(${x} ${y}) rotate(${balanco}) scale(${E.back(prog(t, t0, 0.2))})">
      <g transform="scale(${largura} 1)"><rect x="-35" y="7" width="78" height="66" fill="${K.tinta}"/>
      <rect x="-40" y="2" width="78" height="66" fill="${sabe ? K.destaque : sagaDe(ep).cor}" stroke="${K.tinta}" stroke-width="4"/>
      <text x="-1" y="53" text-anchor="middle" font-family="${K.titulo}" font-size="50" fill="${K.tinta}">${sabe ? '!' : '?'}</text></g>
      <rect x="-5" y="-9" width="10" height="24" rx="2" fill="${K.madeira}" stroke="${K.tinta}" stroke-width="2.5"/></g>`;
  });
  return out;
}

function cenaCinquenta(t) {
  const x = 730;
  let out = lucasFalando(1735, 182, 100, t, 'l1', ini('l1') - 0.1);
  if (t < T.cinquenta) {
    out += linhaDeTexto(dita('l1', 0, 1), x, 420, 150, t);
    out += linhaDeTexto(dita('l1', 2, 3), x, 610, 200, t, { sublinhar: P('l1', 3) + 0.12 });
  } else if (t < T.perguntando) {
    out += linhaDeTexto(dita('l1', 4, 4), x, 288, 150, t);
    out += linhaDeTexto(dita('l1', 5, 5), x, 440, 150, t);
  } else if (t < T.aprendendo) {
    out += linhaDeTexto(dita('l1', 6, 9), x, 258, 68, t);
    out += linhaDeTexto(dita('l1', 10, 12), x, 400, 94, t, { sublinhar: P('l1', 12) + 0.1 });
  } else {
    out = chip('DAVI', x, 78, t, T.aprendendo - 0.05) + linhaDeTexto(dita('d7', 0, 1), x, 370, 128, t, { sublinhar: P('d7', 1) + 0.1 });
  }
  return out + varais(t) + nomesNoVaral(t);
}

// ---------------------------------------------------------------- cena 3: o peba se solta da beta
function cenaBeta(t) {
  const chao = 905, solta = T.beta + 0.12;
  const puxando = prog(t, T.toca, solta - T.toca);
  const arranque = Math.max(0, t - solta);
  const x = 800 + 270 * E.out(puxando) + 18 * Math.sin(t * 22) * (puxando > 0.45 && t < solta ? 1 : 0) + 2600 * arranque * arranque + 420 * arranque;
  const entrada = E.out(prog(t, T.toca, 0.3));
  const rabo = [x - 250, chao - 60];
  const estaca = [430, chao];
  let corda = '';
  if (t < solta) {
    const folga = 130 * (1 - prog(t, T.toca, 0.9));
    corda = PM.barbante(estaca[0] + 14, estaca[1] - 150, rabo[0], rabo[1], folga, 12);
  } else {
    const q = prog(t, solta, 0.4);
    corda = PM.barbante(estaca[0] + 14, estaca[1] - 150, lerp(estaca[0] + 330, estaca[0] + 60, E.out(q)), lerp(chao - 160, chao - 8, E.in(q)), 60 * q, 12)
      + PM.barbante(rabo[0], rabo[1], rabo[0] - 150, rabo[1] + 26 * Math.sin(t * 24), 10, 12);
  }
  const tomba = t < solta ? 3.5 * Math.sin(t * 24) * (puxando > 0.45 ? 1 : 0.2) : -78 * E.in(prog(t, solta, 0.45));
  const placa = `<g transform="translate(${estaca[0]} ${chao}) rotate(${tomba})">
    <rect x="-13" y="-330" width="26" height="345" fill="${K.madeira}" stroke="${K.tinta}" stroke-width="5"/>
    <rect x="-126" y="-352" width="270" height="138" fill="${K.tinta}"/>
    <rect x="-135" y="-362" width="270" height="138" fill="${SAGAS.software.cor}" stroke="${K.tinta}" stroke-width="6"/>
    <text x="0" y="-264" text-anchor="middle" font-family="${K.titulo}" font-size="96" fill="${K.tinta}">beta</text></g>`;
  let poeira = '';
  if (arranque > 0) {
    const r = aleatorio(5);
    for (let i = 0; i < 26; i++) {
      const a = -Math.PI * (0.1 + 0.75 * r()), v = 260 + 620 * r(), g = 6 + 15 * r();
      const px = 800 + v * Math.cos(a) * arranque * 1.4, py = chao - 14 + v * Math.sin(a) * arranque + 900 * arranque * arranque;
      if (py < chao + 20) poeira += `<circle cx="${px}" cy="${py}" r="${g}" fill="${K.tinta}"/>`;
    }
  }
  return `<g opacity="${clamp(entrada * 3)}">
    <path d="M0 ${chao}Q480 ${chao - 10} 960 ${chao}T1920 ${chao}V1080H0Z" fill="${K.papel3}"/><path d="M0 ${chao}Q480 ${chao - 10} 960 ${chao}T1920 ${chao}" fill="none" stroke="${K.tinta}" stroke-width="8"/>
    ${corda}${placa}${PM.peba(x, chao + 4, 560, K.tinta, K.papel, true, t * (t < solta ? 14 : 30))}${poeira}
    ${lucasFalando(1735, 182, 100, t, 'l2', T.toca + 0.1)}
    ${linhaDeTexto(dita('l2', 0, 2), 760, 256, 92, t)}
    ${linhaDeTexto(dita('l2', 3, 5), 760, 456, 176, t, { sublinhar: T.beta + 0.12 })}</g>`;
}

// ---------------------------------------------------------------- cena 4: está no ar
function cenaNoAr(t) {
  const cresce = prog(t, T.negativo, T.fim - T.negativo);
  let ondas = '';
  for (let i = 0; i < 7; i++) {
    const r = ((t - T.negativo) * 330 + i * 190) % 1330;
    ondas += `<circle cx="960" cy="560" r="${r}" fill="none" stroke="${K.papel}" stroke-width="${10 - r / 160}" opacity="${0.26 * (1 - r / 1330)}" stroke-dasharray="46 16"/>`;
  }
  const base = `<rect width="${LARG}" height="${ALT}" fill="${K.tinta}"/>${ondas}`;
  if (t >= T.bora - 0.06) {
    const r = reacao(t, ['d8']);
    return base + retrato('davi', 560, 540, 560, { escala: r.escala * E.back(prog(t, T.bora - 0.06, 0.2)), rot: -4 + r.rot, sombra: 18, borda: K.papel })
      + linhaDeTexto(dita('d8', 0, 0), 930, 500, 190, t, { cor: K.papel }) + linhaDeTexto(dita('d8', 1, 1), 930, 740, 250, t, { cor: K.destaque });
  }
  const s = 1 + 0.05 * cresce;
  return base + `<g transform="translate(960 540) scale(${s}) translate(-960 -540)">
    ${linhaDeTexto(dita('l2', 6, 8), 960, 330, 210, t, { centro: true, cor: K.papel })}
    ${linhaDeTexto(dita('l2', 9, 10), 960, 480, 104, t, { centro: true, cor: K.papel })}
    ${linhaDeTexto(dita('l2', 11, 12), 960, 695, 210, t, { centro: true, cor: K.destaque })}
    ${linhaDeTexto(dita('l2', 13, 14), 960, 880, 130, t, { centro: true, cor: K.papel })}</g>`;
}

// ---------------------------------------------------------------- cena 5: a prensa final
function cenaFinal(t, t0) {
  const d = t - t0;
  const r = aleatorio(23);
  let papeis = '';
  PUBLICADOS.forEach(ep => {
    const a = -Math.PI * r(), v = 700 + 1500 * r(), giro = 700 * (r() - 0.5), l = 40 + 30 * r();
    const freio = (1 - Math.exp(-2.1 * d)) / 2.1;
    const x = 960 + v * Math.cos(a) * freio * 1.5, y = 600 + v * Math.sin(a) * freio * 1.15 + 190 * d * d;
    if (y < 1160) papeis += `<g transform="translate(${x} ${y}) rotate(${giro * d}) scale(${0.35 + 0.65 * Math.abs(Math.cos(d * 5 + v))} 1)">
      <rect x="${-l / 2}" y="${-l / 2}" width="${l}" height="${l * 0.84}" fill="${sagaDe(ep).cor}" stroke="${K.tinta}" stroke-width="4"/></g>`;
  });
  const corda = E.out(prog(d, 0.45, 0.5));
  let varal = '';
  if (corda > 0) {
    varal = PM.barbante(-20, 74, 1940, 74, 70, 9, corda);
    PERSONAS.forEach((nome, i) => {
      const q = d - 0.6 - i * 0.075;
      if (q < 0) return;
      const x = 225 + i * 210, y = 74 + 35 * (1 - Math.pow((x - 960) / 980, 2)) * 1;
      const rot = pendulo(q, i % 2 ? 24 : -24, 0.8, 1.5) + 1.6 * Math.sin(t * 1.7 + i);
      varal += `<g transform="translate(${x} ${y}) rotate(${rot}) scale(${E.back(prog(q, 0, 0.25))})">${retrato(nome, 0, 100, 172, { sombra: 0 })}${PM.pregador(0, 8, 1.2)}</g>`;
    });
  }
  const anda = E.out(prog(d, 0.5, 2.2));
  const xPeba = lerp(-260, 1560, anda);
  const tira = E.back(prog(d, 1.05, 0.35));
  const legenda = 'primeira versão oficial', wT = medir(legenda, 66) + 90;
  const url = E.out(prog(d, 1.7, 0.4));
  const titulo = PM.carimbo('Pebacast', 960, 640, 300, t, t0 - 0.04, { ancora: 'middle', rot: 0, dur: 0.18 });
  const flash = Math.max(0, 1 - d / 0.12);
  return `<rect width="${LARG}" height="${ALT}" fill="${K.destaque}"/>${raios(960, 560, t, '#e0a92a', 0.55)}
    <path d="M0 962H1920V1080H0Z" fill="${K.tinta}"/>
    ${varal}${papeis}${titulo}
    <g transform="translate(960 748) rotate(-1.6) scale(${tira})"><rect x="${-wT / 2 + 10}" y="-46" width="${wT}" height="112" fill="${K.papel}"/>
      <rect x="${-wT / 2}" y="-56" width="${wT}" height="112" fill="${K.tinta}"/>
      <text x="0" y="23" text-anchor="middle" font-family="${K.titulo}" font-size="66" fill="${K.destaque}">${legenda}</text></g>
    ${PM.peba(xPeba, 968, 250, K.tinta, K.destaque, true, anda < 0.985 ? t * 16 : 0)}
    <text x="130" y="1034" font-family="${K.texto}" font-weight="700" font-size="44" fill="${K.papel}" opacity="${url}">lucas-jdev.github.io/pebacast</text>
    <text x="1790" y="1034" text-anchor="end" font-family="${K.texto}" font-weight="600" font-size="40" fill="${K.papel}" opacity="${url}">Spotify · YouTube Music</text>
    ${flash > 0 ? `<rect width="${LARG}" height="${ALT}" fill="${K.branco}" opacity="${flash * 0.85}"/>` : ''}`;
}

// ---------------------------------------------------------------- montagem
function quadro(t, f) {
  PM.montar(f, t);
  const [dx, dy] = PM.tremida(t, IMPACTOS, 11), [fx, fy] = PM.tremida(t, [T.fim, T.fim + 0.06], 26);
  const saga = t < T.toca ? { cena: 'cena-vila' } : { cena: 'cena-litoral' };
  let cena, fundo = PM.fundo(f, t, saga);
  if (t >= T.fim) { cena = cenaFinal(t, T.fim); fundo = ''; }
  else if (t >= T.negativo) { cena = cenaNoAr(t); fundo = ''; }
  else if (t >= T.toca) cena = cenaBeta(t);
  else cena = (t >= T.queda ? cenaCinquenta(t) : '') + cenaNaoSei(t);
  return { fundo, cena: `<g transform="translate(${dx + fx} ${dy + fy})">${cena}</g>`, negativo: '', legenda: '' };
}

function quadroEncerramento(t, f) {
  PM.montar(f, t);
  return { fundo: '', cena: cenaFinal(t, 0.25), negativo: '', legenda: '' };
}

function eventosSonoros() {
  const ev = [];
  const e = (t, tipo, ganho = 1) => ev.push({ t: +Math.max(0, t).toFixed(3), tipo, ganho });
  e(0.02, 'papel', 0.6);
  FICHAS.forEach(f => e(ini(f.id), 'carimbo', 0.55));
  e(T.perdido - 0.04, 'corte', 0.45); e(P('d6', 4), 'carimbo', 0.8);
  e(T.queda, 'queda', 1); FICHAS.forEach((f, i) => e(T.queda + 0.32 + i * 0.045, 'papel', 0.35));
  e(P('l1', 0), 'carimbo', 0.4); e(P('l1', 3), 'carimbo', 0.8);
  e(T.cinquenta - 0.1, 'sisal', 0.6); e(T.cinquenta, 'carimbo', 0.6);
  const passo = (T.perguntando - T.cinquenta) / 25;
  for (let i = 0; i < 25; i++) e(T.cinquenta + i * passo, 'tique', 0.4);
  e(P('l1', 10), 'carimbo', 0.45); e(P('l1', 12), 'carimbo', 0.8);
  for (let i = 0; i < 7; i++) e(T.perguntando + 0.12 + i * (P('l1', 12) - 0.02 - T.perguntando) / 6, 'papel', 0.5);
  e(T.aprendendo, 'carimbo', 0.6); for (let i = 0; i < 12; i++) e(T.aprendendo + 0.1 + i * 0.035, 'tique', 0.45);
  e(T.toca, 'papel', 0.8); e(T.toca + 0.35, 'sisal', 0.8); e(T.toca + 1.0, 'sisal', 0.8);
  for (let x = T.toca + 0.2; x < T.beta; x += 0.14) e(x, 'passo', 0.4);
  e(T.beta, 'carimbo', 1); e(T.beta + 0.1, 'rasgo', 1.2); e(T.beta + 0.14, 'puxao', 0.8); e(T.beta + 0.5, 'prensa', 0.35);
  e(T.negativo, 'corte', 1); e(P('l2', 6), 'carimbo', 0.7); e(P('l2', 8), 'carimbo', 1); e(P('l2', 11), 'carimbo', 0.7); e(T.oficial, 'carimbo', 1.1); e(P('l2', 14), 'carimbo', 0.8);
  e(T.bora - 0.03, 'papel', 0.7); e(P('d8', 1), 'carimbo', 0.8);
  return ev.concat(eventosDoFim(T.fim));
}

function eventosDoFim(t0) {
  const ev = [];
  const e = (d, tipo, ganho = 1) => ev.push({ t: +(t0 + d).toFixed(3), tipo, ganho });
  e(-0.5, 'puxao', 0.9); e(0, 'prensa', 1.4); e(0.02, 'corte', 0.9); e(0.1, 'papel', 1); e(0.3, 'papel', 0.7);
  e(0.45, 'sisal', 0.6); PERSONAS.forEach((_, i) => e(0.62 + i * 0.075, 'pregador', 0.55));
  e(1.1, 'carimbo', 0.9); e(1.7, 'brilho', 0.7);
  for (let d = 0.6; d < 2.3; d += 0.17) e(d, 'passo', 0.3);
  return ev;
}
