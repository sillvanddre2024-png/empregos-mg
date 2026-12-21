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
LAV, SJ = 'Lavras', 'São João Del Rei'

FONTES = [
    {'fonte': 'BNE', 'cidade': LAV, 'url': 'https://www.bne.com.br/vagas-de-emprego-em-lavras-mg'},
    {'fonte': 'BNE', 'cidade': SJ, 'url': 'https://www.bne.com.br/vagas-de-emprego-em-sao-joao-del-rei-mg'},
    {'fonte': 'InfoJobs', 'cidade': LAV, 'url': 'https://www.infojobs.com.br/empregos-em-lavras,-mg.aspx'},
    {'fonte': 'InfoJobs', 'cidade': SJ, 'url': 'https://www.infojobs.com.br/empregos-em-sao-joao-del-rei,-mg.aspx'},
]

AREAS = [
    ('Estágio', ['estagi', 'aprendiz', 'trainee']),
    ('Indústria', ['produc', 'industri', 'operador', 'mecanic', 'soldador', 'montador', 'manutenc', 'eletricista', 'pedreiro', 'servente', 'pintor']),
    ('Comércio', ['vendedor', 'vendas', 'caixa', 'atendente', 'balconista', 'repositor', 'promotor', 'garcom', 'loja']),
    ('Administrativo', ['administrativ', 'assistente', 'analista', 'secretari', 'recepcion', 'financeiro', 'contab', 'rh']),
]
_robots = {}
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
    for nome, chaves in AREAS:
        if any(k in t for k in chaves): return nome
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

def main():
    agora = int(time.time() * 1000)
    lim = agora - DIAS * 86400000
    try: ant = {v['link']: v for v in json.loads(OUT.read_text('utf-8')).get('vagas', [])}
    except Exception: ant = {}
    novas = {}
    for f in FONTES:
        try:
            if not permitido(f['url']):
                print('robots.txt não permite:', f['url']); continue
            STATS.update(rejeitadas=0, sem_local=0, ex=[])
            itens = extrair(baixar(f['url']), f)
            print(f['fonte'], f['cidade'], len(itens), 'aceitas |', STATS['rejeitadas'], 'de outras cidades |', STATS['sem_local'], 'sem localização')
            for v in itens[:3]: print('   ok:', v['c'], '|', v['g'][:40], '|', v['e'][:25])
            for x in STATS['ex'][:3]: print('   ', x)
        except Exception as e:
            print('ERRO', f['fonte'], f['cidade'], e); continue
        for v in itens:
            t = v['t'] or ant.get(v['link'], {}).get('t') or agora  # sem data: usa 1ª vez que foi vista
            if t < lim or v['link'] in novas: continue
            novas[v['link']] = dict(c=v['c'], g=v['g'], e=v['e'], a=area(v['g']), s=v['s'], d='', t=t, link=v['link'], fonte=f['fonte'])
        time.sleep(3)
    vagas = list(novas.values()) or [v for v in ant.values() if v['t'] >= lim]  # se tudo falhar, mantém as anteriores
    vagas.sort(key=lambda v: -v['t'])
    OUT.write_text(json.dumps(dict(atualizado=agora, vagas=vagas), ensure_ascii=False, indent=1), 'utf-8')
    print('Total:', len(vagas))

if __name__ == '__main__':
    main()
