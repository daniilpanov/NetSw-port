"""ЛР-5: распределение IP-адресов и маршрутов (RIP/Беллман-Форд, CIDR-агрегация)."""
import math, ipaddress
from collections import deque

def network_number(s, sg):
    """n в адресе n.s.0.0. Восстановлено по примеру ЛР-5 (s=21, SG=33 -> 193):
    n = int(247*sqrt((s-1)/SG)) + 1."""
    if sg<=0: raise ValueError('SG must be >0')
    return int(247*math.sqrt(max(s-1,0)/sg))+1

def classful(n):
    if 1<=n<=127: return ('A',8)
    if 128<=n<=191: return ('B',16)
    if 192<=n<=223: return ('C',24)
    if 224<=n<=239: return ('D',None)
    return ('E',None)

def _fmt_ip(x): return str(ipaddress.ip_address(x))
def _fmt_ip_bin(x):
    return '.'.join(f'{byte:08b}' for byte in ipaddress.ip_address(x).packed)

def network_info(s, sg):
    n=network_number(s,sg); cls,prefix=classful(n)
    base=(n<<24)|(s<<16)
    info={'s':s,'SG':sg,'n':n,'network':_fmt_ip(base),'network_bin':_fmt_ip_bin(base),'class':cls,
          'mask': None,'mask_bin':None,'prefix':None,'max_hosts':None}
    if prefix is not None:
        mask=(0xFFFFFFFF << (32-prefix)) & 0xFFFFFFFF
        info['mask']=_fmt_ip(mask); info['mask_bin']=_fmt_ip_bin(mask); info['prefix']=prefix
        if cls in 'ABC': info['max_hosts']=2**(32-prefix)-2
    hexs=':'.join(f'{b:02X}' for b in ipaddress.ip_address(base).packed)
    info['network_hex']=hexs
    info['network_dec_bytes']='.'.join(str(b) for b in ipaddress.ip_address(base).packed)
    return info

def _block_size(hosts_needed):
    need=hosts_needed+2; sz=1
    while sz<need: sz*=2
    return sz

def allocate(s, sg, st, optimize_order=None):
    """Абонентские подсети (по АГ): хосты = АП в группе + 1 порт УК.
    Магистральные подсети (по МЛ): 2 хоста. VLSM от базового адреса класса.
    optimize_order: порядок номеров АГ (для CIDR-упаковки, ЛР-5 п.7)."""
    info=network_info(s,sg)
    if info['prefix'] is None: raise ValueError(f"class {info['class']} has no classful mask")
    base=int(ipaddress.ip_address(info['network']))
    order=optimize_order if optimize_order else list(range(1,len(st.ab.ap_coords)+1))
    cursor=base; subs=[]
    for gi in order:
        if gi<1 or gi>len(st.ab.ap_coords): continue
        grp=st.ab.ap_coords[gi-1]
        hosts=len(grp)+1
        sz=_block_size(hosts)
        if cursor % sz: cursor+=sz-(cursor%sz)
        prefix=32-(sz.bit_length()-1)
        # хосты: первый — порт УК, далее — АП группы по порядку
        entries=[{'ip':_fmt_ip(cursor+1),'owner':'УК'}]+[
            {'ip':_fmt_ip(cursor+2+i),'owner':f'АП-{i+1}'} for i in range(len(grp))]
        subs.append({'kind':'subscriber','ag':gi,'network':_fmt_ip(cursor),'size':sz,
                     'mask':_fmt_ip((0xFFFFFFFF << (32-prefix)) & 0xFFFFFFFF),'prefix':prefix,
                     'hosts':entries,'uk': st.ab.ag_to_uk[gi-1] if gi-1<len(st.ab.ag_to_uk) else None})
        cursor+=sz
    # магистральные подсети после абонентских
    edges=[]
    adj=st.uk.adjacency
    for i in range(len(st.uk.coords)):
        for j in range(i+1,len(st.uk.coords)):
            if i<len(adj) and j<len(adj[i]) and adj[i][j]: edges.append((i+1,j+1))
    if cursor % 4: cursor+=4-(cursor%4)
    mls=[]
    for (a,b) in edges:
        sz=4; prefix=30
        mls.append({'kind':'trunk','uk_pair':[a,b],'network':_fmt_ip(cursor),'size':sz,
                    'mask':'255.255.255.252' if info['prefix']>=24 else _fmt_ip((0xFFFFFFFF<<2)&0xFFFFFFFF),
                    'prefix':prefix,
                    'hosts':[{'ip':_fmt_ip(cursor+1),'owner':f'УК-{a}'},{'ip':_fmt_ip(cursor+2),'owner':f'УК-{b}'}]})
        cursor+=sz
    return {'network_info':info,'subscriber_subnets':subs,'trunk_subnets':mls,
            'edges':edges,'next_free':_fmt_ip(cursor)}

def bellman_ford_paths(adj, source):
    """Кратчайшие пути по хопам (RIP): dist, next_hop, paths от source.
    adj может быть матрицей смежности NxN (0/1) или списком соседей."""
    n=len(adj)
    if n and all(isinstance(r,(list,tuple)) and len(r)==n for r in adj) and all(v in (0,1) for r in adj for v in r):
        adj=[[j for j,v in enumerate(row) if v] for row in adj]
    INF=float('inf')
    dist=[INF]*n; par=[-1]*n; dist[source]=0
    for _ in range(n-1):
        changed=False
        for u in range(n):
            if dist[u]==INF: continue
            for v in adj[u]:
                if dist[u]+1<dist[v]: dist[v]=dist[u]+1; par[v]=u; changed=True
        if not changed: break
    paths=[]
    for t in range(n):
        if dist[t]==INF: paths.append([])
        else:
            p=[]; cur=t
            while cur!=-1: p.append(cur+1); cur=par[cur]
            paths.append(list(reversed(p)))
    return dist,paths

def shortest_paths_text(st):
    adj=st.uk.adjacency; lines=[]
    for s in range(len(st.uk.coords)):
        _,paths=bellman_ford_paths(adj,s)
        lines.append(f'Состав путей от УК-{s+1}:')
        for t,p in enumerate(paths): lines.append(f"  {s+1} -> {t+1}: {' '.join(map(str,p)) if p else '-'}")
    return '\n'.join(lines)

def routing_table(st, alloc, uk_number):
    """МАТ маршрутизатора УК-uk_number по абонентским подсетям."""
    adj=st.uk.adjacency; src=uk_number-1
    dist,paths=bellman_ford_paths(adj,src)
    sub_by_ag={s['ag']:s for s in alloc['subscriber_subnets']}
    trunk_by_pair={(t['uk_pair'][0],t['uk_pair'][1]):t for t in alloc['trunk_subnets']}
    def trunk_ip(a,b,owner_uk):
        t=trunk_by_pair.get((min(a,b),max(a,b)))
        if not t: return None
        for h in t['hosts']:
            if h['owner']==f'УК-{owner_uk}': return h['ip']
        return None
    rows=[]
    for ag in sorted(sub_by_ag):
        sub=sub_by_ag[ag]; target_uk=sub['uk'] or ag
        t=target_uk-1
        if t==src:
            rows.append({'dest':sub['network'],'mask_prefix':f"{sub['mask']}/{sub['prefix']}",
                         'next_hop':None,'out_port':trunk_ip(uk_number,uk_number,uk_number) or None,
                         'metric':0,'ag':ag,'via':[uk_number]})
            # выходной порт на свою абонентскую подсеть = хост УК этой подсети
            own=[h['ip'] for h in sub['hosts'] if h['owner']=='УК']
            rows[-1]['out_port']=own[0] if own else None
            continue
        path=paths[t]
        if not path or len(path)<2: continue
        nxt=path[1]
        rows.append({'dest':sub['network'],'mask_prefix':f"{sub['mask']}/{sub['prefix']}",
                     'next_hop':trunk_ip(nxt,uk_number,nxt),'out_port':trunk_ip(uk_number,nxt,uk_number),
                     'metric':dist[t],'ag':ag,'via':path})
    return {'uk':uk_number,'paths_from':paths,'routes':rows}

def cid_mask(prefix): return _fmt_ip((0xFFFFFFFF << (32-prefix)) & 0xFFFFFFFF)

def aggregate_routes(rows):
    """Слияние соседних подсетей одного (next_hop,out_port) в суперсеть /p-1 (ЛР-5 п.7).
    Метрика агрегированного маршрута — до точки разветвления (min метрик группы)."""
    work=[]
    for r in rows:
        net=ipaddress.ip_network(f"{r['dest']}/{r['mask_prefix'].split('/')[1]}")
        work.append(dict(network=net,next_hop=r['next_hop'],out_port=r['out_port'],metric=r['metric'],members=[r['ag']]))
    changed=True
    while changed:
        changed=False; work.sort(key=lambda x:(x['next_hop'] or '',x['out_port'] or '',int(x['network'].network_address)))
        used=[False]*len(work); out=[]
        for i,a in enumerate(work):
            if used[i]: continue
            merged=False
            for j in range(i+1,len(work)):
                if used[j]: continue
                b=work[j]
                if (a['next_hop'],a['out_port'])!=(b['next_hop'],b['out_port']): continue
                if a['network'].prefixlen!=b['network'].prefixlen: continue
                sup=a['network'].supernet(prefixlen_diff=1)
                if b['network'] in sup and a['network'] in sup:
                    out.append({'network':sup,'next_hop':a['next_hop'],'out_port':a['out_port'],
                                'metric':min(a['metric'],b['metric']),'members':sorted(a['members']+b['members']),'aggregated':True})
                    used[i]=used[j]=True; merged=True; changed=True; break
            if not merged: out.append(a)
        work=out
    result=[]
    for w in sorted(work,key=lambda x:int(x['network'].network_address)):
        result.append({'dest':str(w['network'].network_address),
                       'mask_prefix':f"{cid_mask(w['network'].prefixlen)}/{w['network'].prefixlen}",
                       'next_hop':w['next_hop'],'out_port':w['out_port'],'metric':w['metric'],
                       'members':w['members'],'aggregated':w.get('aggregated',False)})
    return result
