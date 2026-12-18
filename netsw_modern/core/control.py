"""Подсеть управления ТКС (ЛР-8): ЦУУ на УК-1, ДУУ на выбранных УК, группы ОУ,
вес всех путей R, нагрузки, перегрузки, автоподбор числа ДУУ K=0..N-1."""
import math, itertools
from collections import deque
from .model import *
from .calc import adjacency_list, dist_km, ml_interval_fail, p_bit_seg, _series

WEIGHT_TYPES = {0:'ретр.(шт)',1:'расст.(км)',2:'время(мс)',3:'нагрузка(кбит/с)',4:'Рош.б',5:'Ротс'}

def _edge_weight(st, i, j, wtype):
    a,b=st.uk.coords[i],st.uk.coords[j]; L=dist_km(a,b)
    if wtype==0: return 1.0
    if wtype==1: return L
    if wtype==2: return L/200.0  # 200 км/мс в кабеле (2e8 м/с)
    if wtype==4: return p_bit_seg(st, 2, L)
    if wtype==5: return ml_interval_fail(st, 2, L)
    return 1.0

def weighted_paths(st, wtype=None):
    """Дейкстра по выбранному типу веса. Возвращает (dist_matrix, path_matrix)."""
    import heapq
    wtype = st.const.ctrl_weight_type if wtype is None else wtype
    adj=adjacency_list(st.uk); n=len(adj)
    D=[[float('inf')]*n for _ in range(n)]; P=[[[] for _ in range(n)] for _ in range(n)]
    for s in range(n):
        d=[float('inf')]*n; par=[-1]*n; d[s]=0.0; pq=[(0.0,s)]
        while pq:
            du,u=heapq.heappop(pq)
            if du>d[u]: continue
            for v in adj[u]:
                nd=du+_edge_weight(st,u,v,wtype)
                if nd<d[v]-1e-12: d[v]=nd; par[v]=u; heapq.heappush(pq,(nd,v))
        for t in range(n):
            D[s][t]=d[t]
            if d[t]==float('inf'): P[s][t]=[]
            else:
                path=[]; cur=t
                while cur!=-1: path.append(cur+1); cur=par[cur]
                P[s][t]=list(reversed(path))
    return D,P

def _k_factor(st, n_ou_group):
    K=st.const.ctrl_k_factor
    if K>=0: return max(K,0.0)  # множитель объёма упр.инф. ЦС<->НС (формула const.idn)
    a=abs(K)
    if a<=0: return 1.0
    # -1<=K<0: Wou*(1-(1-|K|)^Nou)/|K|  (const_new.idn, геометрическая прогрессия)
    return (1-(1-a)**n_ou_group)/a if a>0 else float(n_ou_group)

def ou_load_kbps(st, n_ou=1):
    rq=st.const.req['telecode']
    bits=rq.msg_volume*1024*8
    return bits*(rq.intensity_per_hour/3600.0)*n_ou/1000.0

def compute_control(st, uu_nodes=None, groups=None):
    """uu_nodes: индексы УК (0-based) с ДУУ (без УК-1). groups: список по УК — номер УУ-владельца (1-based УК с УУ) или None=авто по ближайшему УУ."""
    n=len(st.uk.coords)
    if groups is None and st.uk.group_of_uk and len(st.uk.group_of_uk)==n and any(st.uk.group_of_uk):
        groups=list(st.uk.group_of_uk)
    if uu_nodes is None and st.uk.uu_of_uk and len(st.uk.uu_of_uk)==n:
        uu_nodes=[i for i,v in enumerate(st.uk.uu_of_uk) if v>0 and i!=0]
    if uu_nodes is None: uu_nodes=[]
    D,P=weighted_paths(st)
    uu_all=[0]+sorted(uu_nodes)
    if groups is None:
        groups=[]
        for i in range(n):
            best=min(uu_all, key=lambda u:(D[u][i],u))
            groups.append(best+1)
    group_members={u+1:[i+1 for i in range(n) if groups[i]==u+1] for u in uu_all}
    # вес всех путей: ЦС->ДУУ + УУ->ОУ
    w_uu=0.0; w_ou=0.0
    for u in uu_all[1:]: w_uu+=D[0][u] if D[0][u]!=float('inf') else 0.0
    for i in range(n):
        u=groups[i]-1
        if 0<=u<n: w_ou+=D[u][i] if D[u][i]!=float('inf') else 0.0
    # нагрузки
    load_per_uu={}; overload=[]
    kf=_k_factor(st, n)
    for u in uu_all:
        cnt=len(group_members.get(u+1,[]))
        load=ou_load_kbps(st,cnt)
        if u!=0: load+=ou_load_kbps(st,1)*cnt*kf*0+ou_load_kbps(st,cnt)*_k_factor(st,cnt)
        load_per_uu[u+1]=load
        if load>st.const.ctrl_load_uu_kbps: overload+=group_members.get(u+1,[])
    # нагрузка на рёбрах: ОУ->УУ плюс ДУУ->ЦС (с K-фактором)
    edge_load={}
    def add_path(path, load):
        for a,b in zip(path,path[1:]):
            key=tuple(sorted((a,b))); edge_load[key]=edge_load.get(key,0.0)+load
    for i in range(n):
        u=groups[i]-1
        if 0<=u<n and P[u][i]: add_path(P[u][i], ou_load_kbps(st,1))
    for u in uu_all[1:]:
        if P[0][u]: add_path(P[0][u], ou_load_kbps(st,len(group_members.get(u+1,[])))*_k_factor(st,len(group_members.get(u+1,[]))))
    overloaded_edges=[list(k) for k,v in edge_load.items() if v>st.const.ctrl_load_ml_kbps]
    return {'weight_type':st.const.ctrl_weight_type,'weight_type_name':WEIGHT_TYPES.get(st.const.ctrl_weight_type,''),
            'uu_nodes':[u+1 for u in uu_all],'n_duu':len(uu_all)-1,
            'groups':groups,'group_members':{str(k):v for k,v in group_members.items()},
            'weight_uu_to_center':w_uu,'weight_ou_to_uu':w_ou,'weight_all':w_uu+w_ou,
            'paths':P,'dist':D,'load_per_uu_kbps':load_per_uu,
            'edge_load_kbps':{f'{a}-{b}':v for (a,b),v in edge_load.items()},
            'overloaded_ou':sorted(set(overload)),'overloaded_edges':overloaded_edges,
            'k_factor':kf}

def auto_groups(st, uu_nodes):
    return compute_control(st, uu_nodes=uu_nodes, groups=None)['groups']

def sweep_k(st):
    """R(K) для K=0..N-1: перебор сочетаний ДУУ (при больших N — жадный подбор)."""
    n=len(st.uk.coords); out=[]
    candidates=list(range(1,n))
    for K in range(0,n):
        if K==0:
            r=compute_control(st,uu_nodes=[],groups=None); out.append({'K':0,'duu':[],'R':r['weight_all']}); continue
        combos=list(itertools.combinations(candidates,K))
        if len(combos)<=2000:
            best=None
            for cb in combos:
                r=compute_control(st,uu_nodes=list(cb),groups=None)
                if best is None or r['weight_all']<best['R']: best={'K':K,'duu':[x+1 for x in cb],'R':r['weight_all']}
            out.append(best)
        else:
            # жадный: по одному ДУУ с максимальным снижением R
            chosen=[]; cur=compute_control(st,uu_nodes=[],groups=None)['weight_all']
            for _ in range(K):
                best=None
                for c in candidates:
                    if c in chosen: continue
                    r=compute_control(st,uu_nodes=chosen+[c],groups=None)
                    if best is None or r['weight_all']<best[0]: best=(r['weight_all'],c)
                chosen.append(best[1]); cur=best[0]
            out.append({'K':K,'duu':[x+1 for x in sorted(chosen)],'R':cur})
    return out
