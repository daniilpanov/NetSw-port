"""ЛР-3: STP/RSTP (корневой коммутатор, root/designated/alternate/backup порты),
VLAN-транки, счётчик соединений ПК-сервер по активному дереву STP."""
import heapq
from collections import defaultdict

# Стоимость портов STP (IEEE 802.1D-1998): скорость Мбит/с -> стоимость
STP_COST_1998 = {10:100, 100:19, 1000:5, 10000:2}
# Современная таблица (802.1t): 10G=1,1G=2,100M=5? используем 1998 как в учебных задачах; переопределяемо.
DEFAULT_LINK_METRIC = {'FE':19,'1GE':5,'10M':100,'10GE':2}

def _adj(edges):
    adj=defaultdict(list)
    for e in edges:
        a,b=e['a'],e['b']; m=e.get('metric', DEFAULT_LINK_METRIC.get(e.get('type','FE'),19))
        adj[a].append((b,m,e.get('id',f'{a}-{b}'))); adj[b].append((a,m,e.get('id',f'{a}-{b}')))
    return adj

def compute_stp(edges, failed_edge=None):
    """edges: [{a,b,metric|type}]. failed_edge: (a,b) для имитации обрыва (ЛР-3 п.2.7).
    Возвращает корневой коммутатор (мин. номер = мин. bridge ID при равных приоритетах),
    root path cost, роли портов по коммутаторам."""
    es=[]
    for e in edges:
        a,b=e['a'],e['b']
        if failed_edge and tuple(sorted((a,b)))==tuple(sorted(failed_edge)): continue
        es.append(e)
    adj=_adj(es); nodes=sorted(adj.keys())
    if not nodes: return {'root':None,'nodes':[],'ports':{},'active_edges':[]}
    root=min(nodes)
    # Дейкстра от корня
    dist={root:0}; par={}
    pq=[(0,root)]
    while pq:
        d,u=heapq.heappop(pq)
        if d>dist.get(u,1e18): continue
        for v,m,eid in adj[u]:
            nd=d+m
            if nd<dist.get(v,1e18): dist[v]=nd; par[v]=(u,eid,m); heapq.heappush(pq,(nd,v))
    for n_ in nodes: dist.setdefault(n_,None)
    # назначенные порты сегментов: у каждого ребра — сторона с меньшим (dist, bridge id)
    designated={}  # (bridge, neighbor) -> True если порт назначенный
    for e in es:
        a,b=e['a'],e['b']
        ka=(dist.get(a) if dist.get(a) is not None else 10**18, a)
        kb=(dist.get(b) if dist.get(b) is not None else 10**18, b)
        winner=a if ka<kb else b
        designated[(winner, b if winner==a else a)]=True
    ports={}
    for u in nodes:
        plist=[]
        # root port: сосед, минимизирующий (dist[neighbor]+metric, neighbor id)
        cand=[]
        for v,m,eid in adj[u]:
            via = (dist.get(v) if dist.get(v) is not None else 10**18)+m
            cand.append((via,v,m))
        cand.sort()
        root_port=cand[0][1] if (u!=root and cand) else None
        root_via_cost=cand[0][0] if cand and u!=root else 0
        for v,m,eid in sorted(adj[u], key=lambda x:x[0]):
            edge=tuple(sorted((u,v)))
            if u==root:
                role='designated'  # все порты корня назначенные
            elif v==root_port:
                role='root'
            elif designated.get((u,v)):
                role='designated'
            else:
                # альтернативный: второй по качеству путь к корню через другого соседа
                alt_cost=(dist.get(v) if dist.get(v) is not None else 10**18)+m
                role='alternate' if alt_cost!=root_via_cost else 'blocked'
            plist.append({'neighbor':v,'metric':m,'edge':list(edge),'role':role,
                          'root_path_cost_via': (dist.get(v)+m if dist.get(v) is not None else None) if role in ('root','alternate') else None})
        ports[str(u)]={'root_path_cost':dist.get(u),'is_root':u==root,
                       'root_port_neighbor':root_port,'ports':plist}
    active_edges=sorted({tuple(sorted((u,ports[str(u)]['root_port_neighbor'])))
                         for u in nodes if ports[str(u)]['root_port_neighbor'] is not None})
    return {'root':root,'nodes':nodes,'ports':ports,
            'active_edges':[list(e) for e in active_edges],
            'root_path_costs':{str(k):v for k,v in dist.items()}}

def tree_path_edges(stp_result, a, b):
    """Путь между коммутаторами по активному дереву STP (для подсчёта трафика)."""
    adj=defaultdict(list)
    for x,y in stp_result['active_edges']:
        adj[x].append(y); adj[y].append(x)
    from collections import deque
    q=deque([a]); par={a:None}
    while q:
        u=q.popleft()
        if u==b: break
        for v in adj[u]:
            if v not in par: par[v]=u; q.append(v)
    if b not in par: return []
    path=[]; cur=b
    while par[cur] is not None: path.append(tuple(sorted((par[cur],cur)))); cur=par[cur]
    return path

def vlan_analysis(st, stp_result, ap_vlan=None):
    """АП нумеруются внутри группы 1..N (порядок в netsw_ab.idn). VLAN = номер АП в группе.
    ap_to_uk из st.ab.ag_to_uk. Сервер VLAN — УК с макс. числом АП данного VLAN (тупик — мин. номер)."""
    assign = st.ab.ag_to_uk if st.ab.ag_to_uk else []
    aps=[]  # (uk, vlan, index)
    for gi,grp in enumerate(st.ab.ap_coords):
        uk=assign[gi]-1 if gi<len(assign) else None
        for idx,_ in enumerate(grp):
            aps.append({'uk':uk,'ag':gi+1,'vlan':idx+1,'ap_index':idx+1})
    vlans_by_uk=defaultdict(set); count_by_uk_vlan=defaultdict(int)
    for ap in aps:
        if ap['uk'] is not None:
            vlans_by_uk[ap['uk']+1].add(ap['vlan']); count_by_uk_vlan[(ap['uk']+1,ap['vlan'])]+=1
    servers={}
    for v in sorted({ap['vlan'] for ap in aps}):
        best=max(((count_by_uk_vlan.get((uk,v),0),-uk,uk) for uk in vlans_by_uk))
        servers[v]=best[2]
    # транки: рёбра активного дерева, где VLAN есть с обеих сторон
    trunks=[]
    for a,b in stp_result['active_edges']:
        common=sorted(vlans_by_uk.get(a,set())&vlans_by_uk.get(b,set()))
        trunks.append({'edge':[a,b],'vlans':[f'V{v}' for v in common]})
    # соединения АП->сервер своего VLAN по дереву (сам АП на сервере не считается)
    traffic=defaultdict(lambda: defaultdict(int))
    for ap in aps:
        srv=servers[ap['vlan']]
        if ap['uk'] is None or ap['uk']+1==srv: continue
        for e in tree_path_edges(stp_result, ap['uk']+1, srv):
            traffic[e][ap['vlan']]+=1
    edge_load=[]
    for e in sorted(traffic.keys()):
        by={f'V{v}':traffic[e][v] for v in sorted(traffic[e])}
        edge_load.append({'edge':list(e),'by_vlan':by,'total':sum(by.values())})
    # крайние по нагрузке (самая маленькая — только среди рёбер FE, как в ЛР-3 п.4.2)
    return {'aps':aps,'vlans_by_uk':{str(k):sorted(v) for k,v in vlans_by_uk.items()},
            'servers':{str(k):v for k,v in servers.items()},'trunks':trunks,'edge_load':edge_load}
