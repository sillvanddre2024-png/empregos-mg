#!/usr/bin/env python3
"""Coleta vagas de Lavras e São João del-Rei e grava vagas.json.
Só guarda cargo, empresa, cidade, data e link da vaga original (sem copiar o texto completo).
Respeita robots.txt. Para adicionar uma fonte, acrescente uma linha em FONTES."""
import json, re, time, unicodedata, urllib.request, urllib.robotparser
from datetime import datetime
from html import unescape
from pathlib import Path
from urllib.parse import urljoin, urlparse

UA = 'EmpregosMG-Coletor/1.0 (projeto pessoal; respeita robots.txt)'
OUT = Path(__file__).resolve().parent.parent / 'vagas.json'
DIAS = 30
MAX_VERIF = 500  # páginas de vaga abertas por execução (BNE/InfoJobs)
MAX_PAGINAS = 15  # páginas da lista do BNE por cidade
LAV, SJ = 'Lavras', 'São João Del Rei'

FONTES = [
    {'fonte': 'RHF Talentos', 'tipo': 'pandape', 'cidade': LAV, 'url': 'https://rhflavras.pandape.infojobs.com.br/'},
    {'fonte': 'Global RH', 'tipo': 'global', 'cidade': LAV, 'url': 'https://www.rhglobalconsultoria.com.br/vagas.php'},
    {'fonte': 'BNE', 'cidade': LAV, 'url': 'https://www.bne.com.br/vagas-de-emprego-em-lavras-mg'},
    {'fonte': 'BNE', 'cidade': SJ, 'url': 'https://www.bne.com.br/vagas-de-emprego-em-sao-joao-del-rei-mg'},
    {'fonte': 'InfoJobs', 'cidade': LAV, 'url': 'https://www.infojobs.com.br/empregos-em-lavras,-mg.aspx'},
    {'fonte': 'InfoJobs', 'cidade': SJ, 'url': 'https://www.infojobs.com.br/empregos-em-sao-joao-del-rei,-mg.aspx'},
    # SINE-MG (Painel de Vagas) e Prefeitura de Lavras: acrescentar quando a URL/API for confirmada.
]

# Mesma ordem do index.html: a primeira categoria que combinar vence.
AREAS = [
    ('Estágio', r'\b(estagi|aprendiz|trainee)'),
    ('Saúde', r'\b(farmac|enferm|medic|dentista|fisioterap|nutricion|psicolog|cuidador)'),
    ('Comércio', r'\b(vend|caixa|balconista|repositor|promotor|loja|comercial|corretor|frentista)'),
    ('Administrativo', r'\b(administrativ|assistente|analista|secretar|recepcion|financeir|contab|departamento pessoal|rh\b|gerente geral)'),
    ('Serviços', r'\b(limpeza|cozinh|garcom|vigilante|porteiro|motorista|entregador|atendente|servicos gerais)'),
    ('Indústria', r'\b(produc|industri|operador|mecanic|soldador|montador|manutenc|eletric|eletron|pedreiro|servente|pintor|almoxarif|metrologia|qualidade)'),
]
_robots = {}
VER = {'confirmadas': 0, 'outra_cidade': 0, 'nao_abriu': 0, 'sj_sem_confirmar': 0, 'duplicadas_2_cidades': 0}
STATS = {'rejeitadas': 0, 'sem_local': 0, 'ex': []}

def norm(s):
    return unicodedata.normalize('NFD', str(s or '')).encode('ascii', 'ignore').decode().lower()

def permitido(url):
    host = '{0.scheme}://{0.netloc}'.format(urlparse(url))
    if host not in _robots:
        rp = urllib.robotparser.RobotFileParser(host + '/robots.txt')
        try: rp.read()
        except Exception: rp = None
        _robots[host] = rp
    rp = _robots[host]
    return rp is None or rp.can_fetch(UA, url)

def baixar(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'pt-BR'})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read().decode('utf-8', 'replace')

def area(titulo):
    t = norm(titulo)
    for nome, padrao in AREAS:
        if re.search(padrao, t): return nome
    return 'Outras'

def achar_jobs(o, acc):
    if isinstance(o, list):
        for i in o: achar_jobs(i, acc)
    elif isinstance(o, dict):
        tp = o.get('@type')
        if tp == 'JobPosting' or (isinstance(tp, list) and 'JobPosting' in tp): acc.append(o)
        for v in o.values():
            if isinstance(v, (list, dict)): achar_jobs(v, acc)
    return acc

def data_ms(s):
    try: return int(datetime.fromisoformat(str(s)[:10]).timestamp() * 1000)
    except Exception: return None

def salario(j):
    try:
        v = j['baseSalary']['value']
        n = v.get('value') or v.get('minValue')
        return 'R$ {:,.0f}'.format(float(n)).replace(',', '.') if n else ''
    except Exception: return ''

def extrair(html, f):
    vagas = []
    for bloco in re.findall(r'<script[^>]+ld\+json[^>]*>(.*?)</script>', html, re.S | re.I):
        try: dados = json.loads(unescape(bloco))
        except Exception: continue
        for j in achar_jobs(dados, []):
            link = j.get('url') or ''
            tit = unescape(str(j.get('title') or '')).strip()
            if not link or not tit: continue
            loc = j.get('jobLocation')
            loc = loc[0] if isinstance(loc, list) and loc else loc
            cid = ((loc or {}).get('address') or {}).get('addressLocality') if isinstance(loc, dict) else None
            cidade = f['cidade']
            if cid:
                n = norm(cid)
                if 'lavras' in n: cidade = LAV
                elif 'sao joao del' in n: cidade = SJ
                else:
                    STATS['rejeitadas'] += 1
                    STATS['ex'].append('rejeitada: %s (%s)' % (tit[:40], cid))
                    continue
            else:
                STATS['sem_local'] += 1
            org = j.get('hiringOrganization')
            emp = org.get('name', '') if isinstance(org, dict) else ''
            vagas.append(dict(c=cidade, g=tit, e=emp, s=salario(j), t=data_ms(j.get('datePosted')), link=urljoin(f['url'], link)))
    if vagas: return vagas
    # Plano B: links com número de vaga no endereço (ajustar se o site mudar).
    for href, txt in re.findall(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>', html, re.S | re.I):
        txt = unescape(re.sub(r'<[^>]+>', ' ', txt)); txt = re.sub(r'\s+', ' ', txt).strip()
        if 6 <= len(txt) <= 90 and re.search(r'(vaga|emprego|job)', href, re.I) and re.search(r'\d{4,}', href):
            vagas.append(dict(c=f['cidade'], g=txt, e='', s='', t=None, link=urljoin(f['url'], href)))
    return vagas

MESES = {'jan': 1, 'fev': 2, 'mar': 3, 'abr': 4, 'mai': 5, 'jun': 6, 'jul': 7, 'ago': 8, 'set': 9, 'out': 10, 'nov': 11, 'dez': 12}

def cidade_de(txt):
    n = norm(txt)
    if 'lavras' in n: return LAV
    if 'sao joao del' in n: return SJ
    return None

def ms(y, m, d):
    try: return int(datetime(y, m, d).timestamp() * 1000)
    except Exception: return None

def extrair_pandape(html, f):
    """Página de vagas da RHF no Pandapé: cada vaga é um link /Detail/NNN com cargo, cidade e data."""
    vagas, hoje = [], datetime.now()
    for href, inner in re.findall(r'<a[^>]+href="([^"]*/Detail/\d+[^"]*)"[^>]*>(.*?)</a>', html, re.S | re.I):
        txt = re.sub(r'\s+', ' ', unescape(re.sub(r'<[^>]+>', ' ', inner))).strip()
        m = re.match(r'(.+?)\s+(Lavras|S[ãa]o Jo[ãa]o del[- ]Rei)\s*-\s*MG\b', txt, re.I)
        if not m: continue
        sal = re.search(r'R\$\s*[\d.]+,\d{2}', txt)
        d = re.search(r'\b(\d{1,2})\s+(jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)\b', txt, re.I)
        t = None
        if d:
            mes = MESES[d.group(2).lower()]
            ano = hoje.year if mes <= hoje.month else hoje.year - 1
            t = ms(ano, mes, int(d.group(1)))
        vagas.append(dict(c=cidade_de(m.group(2)), g=m.group(1).strip(), e='RHF Talentos', s=sal.group(0) if sal else '', t=t, link=urljoin(f['url'], unescape(href))))
    return vagas

def extrair_global(html, f):
    """Página de vagas da Global RH: #código | cargo | cidade | SALÁRIO | data."""
    texto = unescape(re.sub(r'<(script|style)[^>]*>.*?</\1>', ' ', html, flags=re.S | re.I))
    texto = re.sub(r'\s*\n\s*', '|', re.sub(r'<[^>]+>', '\n', texto))
    links = [unescape(l) for l in re.findall(r'href="([^"]*direciona\.php\?vaga=\d+[^"]*)"', html)]
    vagas = []
    for i, m in enumerate(re.finditer(r'#\d+\|([^|]+)\|([^|]+)\|SAL[ÁA]RIO:\|?\s*([^|]*)\|(\d{2})/(\d{2})/(\d{4})', texto)):
        cid = cidade_de(m.group(2))
        if not cid: continue
        sal = m.group(3).strip()
        vagas.append(dict(c=cid, g=m.group(1).strip(), e='Global Consultoria em RH', s=sal[:30] if sal.startswith('R$') else '',
                          t=ms(int(m.group(6)), int(m.group(5)), int(m.group(4))), link=urljoin(f['url'], links[i]) if i < len(links) else f['url']))
    return vagas

def verificar(link):
    """Abre a página da vaga e lê cidade e empresa reais (dados JobPosting). None se não conseguir."""
    try:
        if not permitido(link): return None
        html = baixar(link); time.sleep(1)
    except Exception:
        return None
    for bloco in re.findall(r'<script[^>]+ld\+json[^>]*>(.*?)</script>', html, re.S | re.I):
        try: dados = json.loads(unescape(bloco))
        except Exception: continue
        for j in achar_jobs(dados, []):
            loc = j.get('jobLocation')
            loc = loc[0] if isinstance(loc, list) and loc else loc
            cid = ((loc or {}).get('address') or {}).get('addressLocality') if isinstance(loc, dict) else None
            org = j.get('hiringOrganization')
            emp = org.get('name', '') if isinstance(org, dict) else ''
            c = cidade_de(cid) if cid else None
            return dict(cidade=c, fora=bool(cid) and not c, empresa=emp, data=data_ms(j.get('datePosted')), salario=salario(j))
    return None

def listar(f):
    """Lê a lista da fonte. No BNE segue ?Page=2, 3... até não aparecer vaga nova."""
    ler = {'pandape': extrair_pandape, 'global': extrair_global}.get(f.get('tipo'), extrair)
    itens = ler(baixar(f['url']), f)
    if f['fonte'] != 'BNE': return itens
    links = {v['link'] for v in itens}
    for n in range(2, MAX_PAGINAS + 1):
        url = '%s?Page=%d' % (f['url'], n)
        if not permitido(url):
            print('   robots.txt não permite:', url); break
        time.sleep(2)
        try: novos = [v for v in ler(baixar(url), f) if v['link'] not in links]
        except Exception as e:
            print('   parou na página', n, e); break
        if not novos: break
        links.update(v['link'] for v in novos)
        itens += novos
    return itens

def main():
    agora = int(time.time() * 1000)
    lim = agora - DIAS * 86400000
    try: antes = json.loads(OUT.read_text('utf-8'))
    except Exception: antes = {}
    ant = {v['link']: v for v in antes.get('vagas', [])}
    velhas, velhas_ant = {}, antes.get('velhas', {})  # vagas vencidas já conferidas: não abrir de novo
    novas, vistos, nver = {}, {}, [0]
    for f in FONTES:
        generico = f.get('tipo') not in ('pandape', 'global')
        try:
            if not permitido(f['url']):
                print('robots.txt não permite:', f['url']); continue
            STATS.update(rejeitadas=0, sem_local=0, ex=[])
            itens = listar(f)
            print(f['fonte'], f['cidade'], len(itens), 'aceitas |', STATS['rejeitadas'], 'de outras cidades |', STATS['sem_local'], 'sem localização')
            for v in itens[:3]: print('   ok:', v['c'], '|', v['g'][:40], '|', v['e'][:25])
            for x in STATS['ex'][:3]: print('   ', x)
        except Exception as e:
            print('ERRO', f['fonte'], f['cidade'], e); continue
        for v in itens:
            vistos.setdefault(v['link'], set()).add(f['cidade'])
            v['g'] = re.sub(r'^Vaga de\s+', '', v['g'], flags=re.I)
            if v['link'] in novas: continue
            if v['link'] in velhas_ant:
                velhas[v['link']] = velhas_ant[v['link']]; continue
            a = ant.get(v['link'])
            t, est, ok = v['t'], False, not generico
            if generico:
                if a and a.get('v') and 'est' in a:  # já conferida e com a data tratada
                    v['c'], v['e'], v['s'], ok = a['c'], a['e'], a['s'], True
                    if not t: t, est = a['t'], a['est']
                elif nver[0] < MAX_VERIF:
                    nver[0] += 1
                    r = verificar(v['link'])
                    if not r: VER['nao_abriu'] += 1
                    if r and r['fora']:
                        VER['outra_cidade'] += 1; continue  # a vaga é de outra cidade
                    if r and r['cidade']: v['c'], ok = r['cidade'], True; VER['confirmadas'] += 1
                    if r and r['empresa']: v['e'] = r['empresa']
                    if r: t, v['s'] = t or r['data'], v['s'] or r['salario']
                if not ok and a and a.get('v'): v['c'], v['e'], ok = a['c'], a['e'], True
                if not ok and f['cidade'] != LAV:
                    VER['sj_sem_confirmar'] += 1; continue  # sem confirmar a cidade, só mantém as de Lavras
            if not t:  # a fonte não informou a data: usa a 1ª vez que a vaga foi vista
                t, est = (a['t'] if a else agora), True
            if t < lim:
                if generico: velhas[v['link']] = t
                continue
            novas[v['link']] = dict(c=v['c'], g=v['g'], e=v['e'], a=area(v['g']), s=v['s'], d='', t=t, est=est, link=v['link'], fonte=f['fonte'], v=ok)
        time.sleep(3)
    for l in [l for l in novas if novas[l]['fonte'] in ('BNE', 'InfoJobs') and not novas[l]['v'] and len(vistos.get(l, ())) > 1]:
        VER['duplicadas_2_cidades'] += 1; del novas[l]  # apareceu nas páginas das duas cidades: provavelmente genérica
    vagas = list(novas.values()) or [v for v in ant.values() if v['t'] >= lim]  # se tudo falhar, mantém as anteriores
    vagas.sort(key=lambda v: -v['t'])
    OUT.write_text(json.dumps(dict(atualizado=agora, vagas=vagas, velhas=velhas or velhas_ant), ensure_ascii=False, indent=1), 'utf-8')
    print('--- Resumo ---')
    for k, n in sorted({(v['fonte'], v['c']): 0 for v in vagas}.items()):
        print('  %s | %s: %d' % (k[0], k[1], sum(1 for v in vagas if (v['fonte'], v['c']) == k)))
    print('  Conferência das vagas BNE/InfoJobs:', VER)
    print('Total:', len(vagas))

if __name__ == '__main__':
    main()
