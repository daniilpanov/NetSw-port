"""Расчётное ядро NetSw: структура, связность, маршруты, качество (достоверность/
своевременность/надёжность), стоимость. Формулы — см. LOGIC_SPEC.md (метод «наихудший
случай»: 2×макс. АЛ + N×макс. МЛ, N — макс. число интервалов кратчайшего пути)."""
import math
from collections import deque
from .model import *

def dist_km(a,b): return math.hypot(a[0]-b[0],a[1]-b[1])*PX_KM

def max_edge_km(met):
    vals=[met['ml_lengths_km'][i-1][j-1] for i,j in met['edges']]
    return max(vals) if vals else 0.0

# ---------------------------------------------------------------- маршруты/связность
def adjacency_list(uk):
    n=len(uk.coords); adj=[[] for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i<n and j<len(uk.adjacency) and j<len(uk.adjacency[i]) and uk.adjacency[i][j]:
                adj[i].append(j)
    return adj

def shortest_paths(adj):
    """BFS по хопам (=Беллман-Форд для единичных весов). Возвращает (dist, paths)."""
    n=len(adj); dist=[[0]*n for _ in range(n)]; paths=[[None]*n for _ in range(n)]
    for s in range(n):
        d=[-1]*n; par=[-1]*n; d[s]=0; q=deque([s])
        while q:
            u=q.popleft()
            for v in adj[u]:
                if d[v]<0: d[v]=d[u]+1; par[v]=u; q.append(v)
        for t in range(n):
            dist[s][t]=d[t]
            if d[t]<0: paths[s][t]=[]
            else:
                p=[]; cur=t
                while cur!=-1: p.append(cur+1); cur=par[cur]
                paths[s][t]=list(reversed(p))
    return dist,paths

def _maxflow_unit(adj,s,t):
    # Эдмондс-Карп, пропускные способности 1 на ребре (неориентир. -> пара дуг)
    n=len(adj); cap=[[0]*n for _ in range(n)]
    for u in range(n):
        for v in adj[u]: cap[u][v]=1
    flow=0
    while True:
        par=[-1]*n; par[s]=s; q=deque([s])
        while q and par[t]<0:
            u=q.popleft()
            for v in range(n):
                if par[v]<0 and cap[u][v]>0: par[v]=u; q.append(v)
        if par[t]<0: break
        # бутылочное горлышко =1 (единичные пропускные)
        v=t
        while v!=s: u=par[v]; cap[u][v]-=1; cap[v][u]+=1; v=u
        flow+=1
    return flow

def connectivity_matrix(adj):
    n=len(adj); M=[[0]*n for _ in range(n)]
    for i in range(n):
        for j in range(i+1,n):
            v=_maxflow_unit(adj,i,j) if i!=j else 0
            M[i][j]=M[j][i]=v
    return M

# ---------------------------------------------------------------- назначение АП->УК и структура
def group_assignment(st):
    """Назначение АП->УК: сохранённое в netsw_ab.idn (ag_to_uk), если валидно;
    иначе УК с минимальной суммарной длиной АЛ группы. Оригинал хранит назначение
    в файле и только пересчитывает при перемещениях (см. (ЛР-2_2): группы разделены
    между двумя УК вручную, суммарная длина АЛ 1720.3 км, а не минимум 425.4)."""
    uk=st.uk.coords; n=len(uk)
    stored=st.ab.ag_to_uk
    if n and len(stored)>=len(st.ab.ap_coords) and all(1<=v<=n for v in stored[:len(st.ab.ap_coords)]):
        return list(stored[:len(st.ab.ap_coords)])
    out=[]
    for grp in st.ab.ap_coords:
        if not uk: out.append(1); continue
        best=min(range(len(uk)), key=lambda k: sum(dist_km(ap,uk[k]) for ap in grp))
        out.append(best+1)
    return out

def bs_assignment(st):
    uk=st.uk.coords; out=[]
    for b in st.bs.stations:
        if not uk: out.append(0); continue
        k=min(range(len(uk)), key=lambda i: dist_km((b['x'],b['y']),uk[i]))
        out.append(k+1)
    return out

def structure_metrics(st):
    uk=st.uk.coords; n=len(uk); adj=adjacency_list(st.uk)
    edges=[(i,j) for i in range(n) for j in range(i+1,n) if j in adj[i]]
    ml_lengths=[[0.0]*n for _ in range(n)]
    for i in range(n):
        for j in range(n): ml_lengths[i][j]=round(dist_km(uk[i],uk[j]),1) if i!=j else 0.0
    dist,paths=shortest_paths(adj) if n else ([],[])
    conn=connectivity_matrix(adj) if n>1 else ([[0]*n for _ in range(n)])
    assign=group_assignment(st) if n and st.ab.ap_coords else []
    al_total=0.0; al_max=0.0; ap_per_uk=[0]*n
    for gi,grp in enumerate(st.ab.ap_coords):
        target=assign[gi]-1 if gi<len(assign) and assign[gi] else -1
        for ap in grp:
            if 0<=target<n:
                L=dist_km(ap,uk[target]); al_total+=L; al_max=max(al_max,L); ap_per_uk[target]+=1
    bs_assign=bs_assignment(st)
    bs_al_max=0.0; bs_per_uk=[0]*n
    for bi,b in enumerate(st.bs.stations):
        t=bs_assign[bi]-1
        if 0<=t<n:
            bs_per_uk[t]+=1; bs_al_max=max(bs_al_max,dist_km((b['x'],b['y']),uk[t]))
    deg=[len(adj[i]) for i in range(n)]
    max_hops=max([d for row in dist for d in row]+[0]) if n else 0
    min_conn=min([conn[i][j] for i in range(n) for j in range(n) if i!=j]) if n>1 else 0
    # зоны БС: сэмплирование сетки 4px для радиус/помех (см. radio.py для точных матриц)
    radio_max=0.0; radio_min_interf=0.0
    if st.bs.stations:
        from .radio import zone_extremes
        ze=zone_extremes(st)
        radio_max=ze['max_own_km']; radio_min_interf=ze['min_interf_km']
    n_po=len(st.bs.stations)
    return {
        'n_uk':n,'n_ml':len(edges),'ml_total_km':round(sum(dist_km(uk[i],uk[j]) for i,j in edges),1),
        'min_connectivity':min_conn,'max_retx':(max_hops-1 if max_hops==1 else max_hops),
        'al_total_km':round(al_total,1),'al_max_km':round(al_max,1),'al_max_km_raw':al_max,
        'bs_al_max_km':round(bs_al_max,1),'radio_max_km':round(radio_max,1),
        'radio_min_interf_km':round(radio_min_interf,1),
        'max_ml_per_uk':max(deg+[0]),'max_ap_per_uk':max(ap_per_uk+[0]),
        'max_bs_per_uk':max(bs_per_uk+[0]),
        'max_mobile_per_bs': int(round(st.bs.n_mobile_objects/n_po)) if n_po and st.var_po.include_mobile_subs else 0,
        'max_fixed_per_bs': int(round(sum(len(g) for g in st.ab.ap_coords)*st.ab.n_subs_per_ap/n_po)) if n_po and st.var_po.include_fixed_subs else 0,
        'ml_lengths_km':ml_lengths,'connectivity':conn,'hop_dist':dist,'paths':paths,
        'ag_to_uk':assign,'bs_to_uk':bs_assign,'ap_per_uk':ap_per_uk,'bs_per_uk':bs_per_uk,
        'edges':[[i+1,j+1] for i,j in edges],
    }

# ---------------------------------------------------------------- среды/ошибки
def media_params(st, media):
    """(p_bit на км, норм.длина, p_отказа сборка...) для типа линии 1..10."""
    c=st.const
    if media in c.media_ml:
        m=c.media_ml[media]; return {'p_per_km':m.p_bit_maxlen/max(m.norm_length_km,1e-9),
            'norm_km':m.norm_length_km,'p_fail_per_km':m.p_fail_per_km,'cost_km_mbps':m.cost_per_km_mbps,'cost_kit':m.cost_kit,
            'p_fail_kit':0.0,'max_speed_mbps':m.max_speed_mbps}
    m=c.media_al.get(media)
    if m: return {'p_per_km':m.p_bit_maxlen/max(m.norm_length_km,1e-9),'norm_km':m.norm_length_km,
        'p_fail_per_km':0.0,'cost_km_mbps':0.0,'cost_kit':m.cost_kit,'p_fail_kit':m.p_fail_kit,'max_speed_mbps':m.max_speed_mbps}
    return {'p_per_km':0.0,'norm_km':2500.0,'p_fail_per_km':0.0,'cost_km_mbps':0.0,'cost_kit':0.0,'p_fail_kit':0.0,'max_speed_mbps':0.0}

def p_bit_seg(st, media, length_km, speed_kbps=None):
    mp=media_params(st,media)
    if media>=4 and speed_kbps:
        from .helpers import pb_xdsl
        return min(pb_xdsl(mp['p_per_km']*mp['norm_km'], mp['norm_km'], mp['max_speed_mbps']*1000.0,
                            length_km, speed_kbps, st.const.cable_atten_db_km),0.5)
    p=mp['p_per_km']*length_km
    return min(p,0.5)

# ---------------------------------------------------------------- кадрирование
def tech_const(st, tech):
    c=st.const.tech
    return {0:None,1:None,2:c.get('X25'),3:c.get('FR'),4:c.get('AAL1'),5:c.get('AAL2'),6:c.get('AAL34'),7:c.get('AAL5')}[tech]

def frame_layout(st, tech, lp: LineParams, tcp=False, ppp=False):
    """(info_bytes, total_bytes, crc_bits, kind) одного кадра/ячейки нижней технологии."""
    tc=tech_const(st,tech)
    if tech in (0,1):
        hdr=5.0 if ppp else 0.0
        return (0.0, hdr, 0, 'message')  # инф. часть = сообщение целиком
    if tech==2: return (lp.x25_frame_info, lp.x25_frame_info+tc.frame_hdr_bytes, tc.crc_bits, 'frame')
    if tech==3: return (lp.fr_frame_info, lp.fr_frame_info+tc.frame_hdr_bytes, tc.crc_bits, 'frame')
    if tech in (4,5,6,7):
        info={4:47.0,5:45.0,6:44.0,7:48.0}[tech]
        # frame_hdr из const: AAL1=6(5+1), AAL2=8, AAL34=9, AAL5=5 — суммарный оверхед ячейки
        return (info, info+tc.frame_hdr_bytes, tc.crc_bits, 'cell')
    return (0.0,0.0,0,'message')

def packet_info(st, lp: LineParams, tech):
    if tech==2: return lp.x25_packet_info
    if tech==6: return lp.atm34_packet_info
    if tech==7: return lp.atm5_packet_info
    return 0.0

def segment_counts(st, tech, lp, tcp, tcp_seg_len, msg_bits):
    """Разбивка сообщения: сегменты TCP -> пакеты -> кадры.
    Возвращает dict с числами и объёмами (бит) на уровне сегмента/пакета/кадра."""
    msg_bytes=msg_bits/8.0
    seg_info = tcp_seg_len if tcp and tcp_seg_len>0 else msg_bytes
    n_seg=max(1,math.ceil(msg_bytes/max(seg_info,1))) if seg_info>0 else 1
    seg_total = seg_info + (st.const.tech['TCPIP'].frame_hdr_bytes+st.const.tech['TCPIP'].packet_hdr_bytes if tcp else 0)
    pkt_info = packet_info(st,lp,tech)
    if tech in (2,6,7) and pkt_info>0:
        n_pkt_per_seg=max(1,math.ceil(seg_info/pkt_info))
        pkt_total=pkt_info+tech_const(st,tech).packet_hdr_bytes
    else:
        n_pkt_per_seg=1; pkt_total=seg_total
    finfo,ftotal,crc,kind=frame_layout(st,tech,lp,tcp,False)
    if kind=='message':
        n_fr_per_pkt=1; fr_info=msg_bytes; fr_total=msg_bytes
    else:
        fr_info,fr_total=finfo,ftotal
        n_fr_per_pkt=max(1,math.ceil(pkt_info/fr_info)) if tech in (2,6,7) and pkt_info>0 else max(1,math.ceil(seg_info/max(fr_info,1)))
    tc=tech_const(st,tech)
    return {'n_seg':n_seg,'seg_info_b':seg_info*8,'seg_total_b':seg_total*8,
            'n_pkt_per_seg':n_pkt_per_seg,'pkt_info_b':(pkt_info if pkt_info>0 else seg_info)*8,
            'pkt_total_b':pkt_total*8,'n_fr_per_pkt':n_fr_per_pkt,
            'fr_info_b':fr_info*8,'fr_total_b':fr_total*8,'crc_bits':crc,'kind':kind,
            'n_frames_msg':n_seg*n_pkt_per_seg*n_fr_per_pkt,
            'n_packets_msg':n_seg*n_pkt_per_seg}

def _A1_frame(p, tech, lp, ppp, st):
    """A1: вероятность стирания кадра/ячейки (процедура 0x4C3628, слоты +0x30/+0x38)."""
    from .helpers import binom_tail_ge2, pow_ab
    if tech>3:
        b40=binom_tail_ge2(40,p)
        if tech in (5,6):
            n384={5:360,6:352}[tech]
            b384=binom_tail_ge2(n384,p)
            return 1-(1-b40)*(1-b384)
        return b40
    if tech==2 or (tech in (0,1) and ppp):
        hdr=st.const.tech['X25'].frame_hdr_bytes
        return 1-pow_ab((lp.x25_frame_info+hdr-1)*8, 1-p)
    if tech==3:
        hdr=st.const.tech['FR'].frame_hdr_bytes
        return 1-pow_ab((lp.fr_frame_info+hdr-1)*8, 1-p)
    return 0.0

def _Wtech_bytes(st, tech, lp):
    if tech==2: return lp.x25_frame_info
    if tech==3: return lp.fr_frame_info
    return {4:47.0,5:45.0,6:44.0,7:48.0}[tech]

def _seg_M(p, tech, lp, ppp, simple, wmsg_kb, st):
    """M сегмента до TCP-стадии (simple: ТА/ВА/МТ-ТА слоты; switch: СА/ПК/МТ-СА)."""
    from .helpers import pow_ab
    A1=_A1_frame(p,tech,lp,ppp,st)
    if simple:
        if tech in (0,1):
            return (p/65536.0 if ppp else p), A1
        if tech==2:
            return p/65536.0, A1
        return (1-A1)*p + A1*0.5, A1
    else:
        if tech in (0,1) and not ppp:
            return 1-pow_ab(8000.0*wmsg_kb, 1-p), A1
        if tech in (0,1,2):
            return A1/65536.0, A1
        W=_Wtech_bytes(st,tech,lp)
        return 1-(1-A1)*pow_ab(W*8, 1-p), A1

def _seg_Mtcp(M, A1, p, tech, tcp, tcp_seg_len, msg_bytes, simple, lp, st):
    """TCP/tech6-7 стадия: M1tcp (+0x78/+0x80). A1tcp для tech7 (AAL5): пакетная необнаруженная
    1-(1-A1)^N176 * (1-p)^32, N176 = ячеек в сегменте TCP (1024 Б по умолчанию)."""
    from .helpers import pow_ab
    A1tcp=A1
    if tech==7:
        cell=48.0
        seg_b = tcp_seg_len if tcp and tcp_seg_len>0 else 1024.0
        n176=max(1,int(math.ceil(seg_b/cell)))
        A1tcp=(1-pow_ab(n176,1-A1))*pow_ab(32,1-p)
    if tcp:
        nseg=max(1,int(math.ceil(msg_bytes/max(tcp_seg_len,1)))) if tcp_seg_len>0 else 1
        A1tcp=1-pow_ab(nseg,1-A1tcp)
    if tech<7:
        Mt=M
    else:
        Mt=(1-A1tcp)*M + A1tcp*0.5 if simple else 1-pow_ab(2,1-A1tcp)
    if tcp:
        Mt=Mt/65536.0
    return Mt

def undetected(st, tech, lp, tcp, tcp_seg_len, msg_bits, p_b):
    """Совместимость: необнаруженная на бит/сообщение по технологиям (старая сигнатура)."""
    return p_b, 'bit'

def _series(ps):
    q=1.0
    for p in ps: q*=max(0.0,1.0-p)
    return 1-q

# ---------------------------------------------------------------- надёжность
def ml_interval_fail(st, media, length_km):
    mp=media_params(st,media)
    return 1-(1-mp['p_fail_per_km'])**length_km

def route_reliability(st, met, au: AuParams, mobile=False):
    """Сворачивание этапов Апп.3: интервалы МЛ (серия N) -> параллельные маршруты K
    -> АЛ (2) [+ РК/АЛ-БС для мобильных]. ЦКК/ЦКП p_fail из const (по умолчанию 0)."""
    c=st.const; N=max(met['max_retx'],1); K=max(met['min_connectivity'],1)
    Lmax=max_edge_km(met)
    mlp=ml_interval_fail(st, st.var_net.ml[au.ml_group].media if au.ml_group in st.var_net.ml else 2, Lmax)
    route1=_series([mlp]*N)
    par=route1**K if K>0 else route1
    al_mp=media_params(st, _al_media(st,au))
    al_fail=1-(1-al_mp['p_fail_kit'])*(1-al_mp['p_fail_per_km']*met.get('al_max_km_raw',met['al_max_km']))
    al_stage=_series([al_fail,al_fail])
    ck_fail=c.ckk_p_fail if au.ml_tech in (0,1) else c.ckp_p_fail
    ck_stage=_series([ck_fail]* (2*N))
    stages={'ml_interval':mlp,'ml_route_series':route1,'ml_parallel':par,
            'al_one':al_fail,'al_two_series':al_stage,'switch_series':ck_stage}
    if mobile:
        if not st.bs.stations:
            stages['radio']=0.0; stages['bs_al']=0.0
            return 0.0, stages  # особенность оригинала при отсутствии БС (см. netsw.rez ЛР-1)
        p_pp=c.bs_p_fail_transceiver; p_ant=c.bs_p_fail_antenna
        n_pp_req=max(1, math.ceil(st.var_po.n_transceivers))
        # отказ радиоканала: хотя бы один ПП отказал И нет запаса... упрощённо: np по числу требуемых ПП как параллельный резерв
        radio_fail=(p_pp**n_pp_req) if n_pp_req>1 else p_pp
        bs_mp=media_params(st, st.var_net.bs_al[1].media)
        bs_al_fail=1-(1-bs_mp['p_fail_kit'])*(1-p_ant)
        stages['radio']=radio_fail; stages['bs_al']=bs_al_fail
        parts=[par,al_stage,ck_stage,radio_fail,bs_al_fail]
    else:
        parts=[par,al_stage,ck_stage]
    return _series(parts), stages

def _al_media(st, au):
    lp=st.var_net.al.get(au.al_number)
    return lp.media if lp else 2

# ---------------------------------------------------------------- своевременность (очереди)
def _erlang_c_sojourn(lam_f, t_service_single, c_servers):
    """Среднее время ожидания+обслуживания одного кадра, M/M/c. None при rho>=1."""
    if c_servers<=0: c_servers=1
    mu=1.0/t_service_single if t_service_single>0 else float('inf')
    rho=lam_f/(c_servers*mu) if mu>0 else float('inf')
    if rho>=1: return None, rho
    a=lam_f/mu
    from .helpers import erlang_c_wait_prob
    Pc=erlang_c_wait_prob(c_servers,a)
    wait=Pc*t_service_single/(c_servers*(1-rho))
    return t_service_single+wait, rho

def _perf_bps(st, tech, lp, au_side):
    mb = lp.perf_au_x25 if au_side and tech==2 else lp.perf_au_fr if au_side and tech==3 else \
         lp.perf_au_atm if au_side and tech in (4,5,6,7) else \
         lp.perf_x25 if tech==2 else lp.perf_fr if tech==3 else lp.perf_atm
    return max(mb,1e-9)*1e6*8  # Мбайт/с -> бит/с (1 Мбайт = 1e6 байт)

def _stage_times(st, tech, lp, tcp, tcp_seg_len, msg_bits, lam_msg, c_servers, chan_speed_bps, au_side=False):
    sc=segment_counts(st,tech,lp,tcp,tcp_seg_len,msg_bits)
    fr_total=sc['fr_total_b'] if sc['kind']!='message' else msg_bits
    t_kom=fr_total/_perf_bps(st,tech,lp,au_side) if tech not in (0,1) else 0.0
    t_kan=fr_total/max(chan_speed_bps,1.0)
    t_serv=t_kom+t_kan
    lam_f=lam_msg*sc['n_frames_msg']
    soj,rho=_erlang_c_sojourn(lam_f, t_serv, c_servers)
    if soj is None:
        stage_total=CAP_S; frame_soj=None
    else:
        frame_soj=soj; stage_total=soj*sc['n_frames_msg']
    return {'stage_total_s':stage_total,'frame_sojourn_s':frame_soj,'rho':rho,'t_serv_s':t_serv,
            't_kom_s':t_kom,'t_kan_s':t_kan,'lam_msg':lam_msg,'lam_frame':lam_f,'sc':sc,'n_servers':c_servers}

def route_timeliness(st, met, au: AuParams, mobile_kind=None):
    """Пять стадий Апп.2. mobile_kind: None|'MTA'|'MSA' — добавляется радиоканал+АЛ-БС."""
    c=st.const; svc=ROUTE_SERVICE[mobile_kind or _au_of(au)]
    rq=c.req[svc]
    if svc in ('speech','video'):
        rate=au.au_speed_kbps
        # сжатие: скорость АУ уже задана; длительность сообщения в мин -> бит
        msg_bits=rq.msg_volume*60.0*rate*1000.0
    else:
        msg_bits=rq.msg_volume*8000.0
    lam_per_sub=rq.intensity_per_hour/3600.0
    lam_ap=au.count_per_ap*st.ab.n_subs_per_ap*lam_per_sub
    lam_uk=lam_ap*max(met['ap_per_uk']+[1])
    lam_total=lam_ap*max(1,sum(len(g) for g in st.ab.ap_coords))
    al_lp=st.var_net.al[au.al_number]; ml_lp=st.var_net.ml[au.ml_group]
    N=max(met['max_retx'],1)
    v_media=200000.0  # км/с в кабеле (2e8 м/с)
    prop=2*met.get('al_max_km_raw',met['al_max_km'])/v_media + N*max_edge_km(met)/v_media
    stages={}
    if mobile_kind:
        if not st.bs.stations:
            return {'Tc_s':CAP_S,'Tz_s':CAP_S,'stages':{'radio_cap':CAP_S},'msg_bits':msg_bits,'no_bs':True}
        vp=st.var_po
        tech_r=vp.tech_ta if mobile_kind=='MTA' else vp.tech_sa
        lp_r=st.var_net.bs_al[1]
        speed_r=(vp.radio_speed_ta_kbps if mobile_kind=='MTA' else vp.radio_speed_sa_kbps)*1000.0
        stages['radio']= _stage_times(st,tech_r,lp_r,False,0,msg_bits,lam_ap, max(1,vp.n_channels_per_carrier), speed_r, True)
        prop+=met['radio_max_km']/300000.0 + met['bs_al_max_km']/v_media
        lam_ap_r=lam_ap
    else:
        lam_ap_r=lam_ap
    al_spd=al_lp.channel_speed_kbps*1000.0; ml_spd=ml_lp.channel_speed_kbps*1000.0
    stages['abs_al']=_stage_times(st,au.al_tech,al_lp,au.tcp_al,au.tcp_seg_len_al,msg_bits,lam_ap_r,al_lp.n_channels,al_spd,True)
    stages['al_sl']=_stage_times(st,au.al_tech,al_lp,au.tcp_al,au.tcp_seg_len_al,msg_bits,lam_uk,max(1,al_lp.n_connecting),al_spd,False)
    stages['sl_ml']=_stage_times(st,au.ml_tech,ml_lp,au.tcp_ml,au.tcp_seg_len_ml,msg_bits,lam_total,ml_lp.n_channels,ml_spd,False)
    stages['ml_sl']=_stage_times(st,au.ml_tech,ml_lp,au.tcp_ml,au.tcp_seg_len_ml,msg_bits,lam_uk,ml_lp.n_channels,ml_spd,False)
    stages['sl_al']=_stage_times(st,au.al_tech,al_lp,au.tcp_al,au.tcp_seg_len_al,msg_bits,lam_ap_r,max(1,al_lp.n_connecting),al_spd,False)
    Tc=prop+sum(s['stage_total_s'] for s in stages.values())
    # Задержка фрагмента (речь/видео): сумма времён коммутации одного фрагмента по стадиям
    # + распространение. Фрагмент = кодек-порция 20 мс (при КК/ФЗК) или один кадр/ячейка.
    if svc in ('speech','video'):
        chunk_bits=au.au_speed_kbps*1000.0*0.02
        Tz=prop
        for sname,s in stages.items():
            w=s['sc']['fr_total_b'] if s['sc']['kind']!='message' else chunk_bits
            Tz+=s['t_kom_s']*(w/max(s['sc']['fr_total_b'],1.0)) if s['sc']['fr_total_b']>0 else s['t_kom_s']
    else:
        Tz=0.0
    return {'Tc_s':Tc,'Tz_s':Tz,'stages':stages,'msg_bits':msg_bits,'prop_s':prop}

def _au_of(au):
    return {id(v):k for k,v in AU_PARAMS_CACHE.items()}.get(id(au),'TA')
AU_PARAMS_CACHE={}

def p_exceed(mean_s, req_s):
    if mean_s is None or req_s is None or req_s<=0: return 0.0
    if mean_s>=CAP_S: return 1.0
    return math.exp(-req_s/max(mean_s,1e-12))

# ---------------------------------------------------------------- качество маршрута
def route_quality(st, met, route_au, mobile_kind=None):
    """route_au: 'TA'|'SA'|'PC'|'VA'; mobile_kind: None|'MTA'|'MSA'."""
    c=st.const; au=st.var_net.au[route_au]
    AU_PARAMS_CACHE[route_au]=au
    svc=ROUTE_SERVICE[mobile_kind or route_au]; rq=c.req[svc]
    N=max(met['max_retx'],1)
    al_lp=st.var_net.al[au.al_number]; ml_lp=st.var_net.ml[au.ml_group]
    Lml_max=max_edge_km(met)
    p_al=p_bit_seg(st,al_lp.media,met.get('al_max_km_raw',met['al_max_km']),al_lp.channel_speed_kbps*al_lp.n_channels)
    p_ml=p_bit_seg(st,ml_lp.media,Lml_max,ml_lp.channel_speed_kbps*ml_lp.n_channels)
    if svc in ('speech','video'): msg_bits=rq.msg_volume*60*au.au_speed_kbps*1000
    else: msg_bits=rq.msg_volume*1024*8
    segments=[]
    if mobile_kind:
        if not st.bs.stations:
            tl={'Tc_s':CAP_S,'Tz_s':CAP_S,'stages':{},'msg_bits':msg_bits,'no_bs':True}
            return {'route':f"{'МТ-ТА' if mobile_kind=='MTA' else 'МТ-СА'}",'err':0.0,'err_unit':('bit' if svc in ('speech','video') else 'message'),
                    'Tc_s':CAP_S,'Tz_s':CAP_S,'p_tc_exceed':0.0,'p_tz_exceed':1.0,'p_out':0.0,'no_bs':True,
                    'req':{'err':rq.p_err_req,'Tc_s':rq.t_delivery_req*(60 if rq.is_minutes else 1),'Tz_s':rq.t_delay_req_s,
                           'p_tc':rq.p_t_delivery_req,'p_tz':rq.p_t_delay_req,'p_out':c.p_no_link_req},
                    'ok':{'err':True,'tc':True,'tz':False,'p_out':True},'timeliness':tl,'reliability':{},'segments':[]}
        from .radio import radio_p_bit
        vp=st.var_po
        tech_r=vp.tech_ta if mobile_kind=='MTA' else vp.tech_sa
        p_radio,_info=radio_p_bit(st, met['radio_max_km'], mobile_kind)
        p_bsal=p_bit_seg(st, st.var_net.bs_al[1].media, met['bs_al_max_km'], st.var_net.bs_al[1].channel_speed_kbps*st.var_net.bs_al[1].n_channels)
        segments.append({'name':'РК','media':None,'length_km':met['radio_max_km'],'p_bit':p_radio,'tech':tech_r})
        segments.append({'name':'АЛ-БС','media':st.var_net.bs_al[1].media,'length_km':met['bs_al_max_km'],'p_bit':p_bsal,'tech':st.var_net.bs_al[1].tech})
    segments.append({'name':'АЛ','media':al_lp.media,'length_km':met['al_max_km'],'p_bit':p_al,'tech':au.al_tech,'count':2})
    segments.append({'name':'МЛ','media':ml_lp.media,'length_km':Lml_max,'p_bit':p_ml,'tech':au.ml_tech,'count':N})
    # достоверность — слотовая модель процедуры 0x4C3628 (simple: ТА/ВА, switch: СА/ПК)
    simple = svc in ('speech','video')
    if svc in ('speech','video'): msg_bytes=msg_bits/8.0
    else: msg_bytes=rq.msg_volume*1000.0
    wmsg_kb = rq.msg_volume if svc in ('telecode','data') else msg_bytes/1000.0
    def seg_mtcp(p_bit, tech, lp, tcp, seglen, ppp):
        M,A1=_seg_M(p_bit,tech,lp,ppp,simple,wmsg_kb,st)
        return _seg_Mtcp(M,A1,p_bit,tech,tcp,seglen,msg_bytes,simple,lp,st)
    Mt_al=seg_mtcp(p_al,au.al_tech,al_lp,bool(au.tcp_al),au.tcp_seg_len_al,bool(au.ppp))
    Mt_ml=seg_mtcp(p_ml,au.ml_tech,ml_lp,bool(au.tcp_ml),au.tcp_seg_len_ml,bool(au.ppp))
    Mt_ml_rep=1-(1-Mt_ml)**N
    if mobile_kind:
        Mt_radio=seg_mtcp(p_radio,tech_r,st.var_net.bs_al[1],False,0,False)
        Mt_bsal=seg_mtcp(p_bsal,st.var_net.bs_al[1].tech,st.var_net.bs_al[1],False,0,False)
        err=_series([Mt_radio,Mt_bsal,Mt_al,Mt_al,Mt_ml_rep]); err_unit='bit' if simple else 'message'
    else:
        err=1-(1-Mt_al)**2*(1-Mt_ml_rep); err_unit='bit' if simple else 'message'
    err=max(0.0,min(1.0,err))
    tl=route_timeliness(st,met,au,mobile_kind)
    rel,rel_st=route_reliability(st,met,au,mobile=bool(mobile_kind))
    Tc_req_s=rq.t_delivery_req*(60 if rq.is_minutes else 1)
    p_tc = p_exceed(tl['Tc_s'],Tc_req_s) if tl['Tc_s']<CAP_S else 1.0
    p_tz = p_exceed(tl['Tz_s'],rq.t_delay_req_s) if rq.t_delay_req_s>0 else 0.0
    if tl.get('no_bs'): p_tc,p_tz=0.0,1.0
    ok={'err':err<=rq.p_err_req,'tc':p_tc<=rq.p_t_delivery_req,'tz':(p_tz<=rq.p_t_delay_req if rq.t_delay_req_s>0 else True),
        'p_out':rel<=c.p_no_link_req}
    return {'route':{'TA':'ТА-ТА','SA':'СА-СА','PC':'ПК-ПК','VA':'ВА-ВА'}.get(route_au,route_au) if not mobile_kind else ('МТ-ТА' if mobile_kind=='MTA' else 'МТ-СА'),
            'err':err,'err_unit':err_unit,'Tc_s':tl['Tc_s'],'Tz_s':tl['Tz_s'],
            'p_tc_exceed':p_tc,'p_tz_exceed':p_tz,'p_out':rel,
            'req':{'err':rq.p_err_req,'Tc_s':Tc_req_s,'Tz_s':rq.t_delay_req_s,'p_tc':rq.p_t_delivery_req,
                   'p_tz':rq.p_t_delay_req,'p_out':c.p_no_link_req},
            'ok':ok,'timeliness':tl,'reliability':rel_st,'segments':segments}

def all_routes(st, met=None):
    met=met or structure_metrics(st)
    out=[]
    for ra in ('TA','SA','PC','VA'): out.append(route_quality(st,met,ra))
    out.append(route_quality(st,met,'TA','MTA')); out.append(route_quality(st,met,'SA','MSA'))
    return out

# ---------------------------------------------------------------- стоимость
def _tech_impl_cost_unit(st, tech):
    tc=tech_const(st,tech)
    return tc.cost if tc else 0.0

def network_cost(st, met):
    c=st.const; parts={}
    n_ap=sum(len(g) for g in st.ab.ap_coords)
    # устройства АУ
    dev_cost={'TA':c.ta_cost,'SA':c.sa_cost,'PC':c.pc_cost,'VA':c.va_cost}
    parts['au_devices']=0.0
    for au_type,au in st.var_net.au.items():
        cnt=n_ap*au.count_per_ap*st.ab.n_subs_per_ap
        parts['au_devices']+=cnt*dev_cost[au_type]
        # сжатие: скорость АУ ниже несжатой
        if au_type=='TA' and au.au_speed_kbps<c.ta_speed_kbps:
            db=10*math.log10(c.ta_speed_kbps/max(au.au_speed_kbps,1e-9))
            parts['au_devices']+=cnt*c.ta_cost_per_db*max(0.0,db-c.ta_max_compression_db*0)  # плата за каждый дБ сжатия (упрощённо)
        if au_type=='VA' and au.au_speed_kbps<c.va_speed_kbps:
            db=10*math.log10(c.va_speed_kbps/max(au.au_speed_kbps,1e-9))
            parts['au_devices']+=cnt*c.va_cost_per_db*max(0.0,db)
        # реализация технологий в устройстве
        parts['au_devices']+=cnt*(_tech_impl_cost_unit(st,au.al_tech)+_tech_impl_cost_unit(st,au.ml_tech))
        if au.tcp_al or au.tcp_ml: parts['au_devices']+=cnt*c.tech['TCPIP'].cost
    # АЛ: кабель + комплекты на АП (2 конца) по типам
    al_cable=met['al_total_km']*c.cable_cost_per_km
    al_kits=0.0
    for au in st.var_net.au.values():
        mp=media_params(st,_al_media(st,au)); al_kits+=n_ap*2*mp['cost_kit']
    parts['subscriber_lines']=al_cable+al_kits
    # МЛ: по каждому ребру и каждой используемой группе МЛ
    ml_cost=0.0; used_groups={au.ml_group for au in st.var_net.au.values()}
    for gi in used_groups:
        lp=st.var_net.ml.get(gi)
        if not lp or not lp.used: continue
        mp=media_params(st,lp.media); total_mbps=lp.channel_speed_kbps*lp.n_channels/1000.0
        for i,j in [tuple(e) for e in met['edges']]:
            L=met['ml_lengths_km'][i-1][j-1]
            ml_cost+=L*mp['cost_km_mbps']*total_mbps + 2*mp['cost_kit']
    parts['trunk_lines']=ml_cost
    # УК: порты ЦКК/ЦКП + технологии
    n=len(st.uk.coords); ports=sum(st.var_net.ml[g].n_channels for g in used_groups if g in st.var_net.ml)
    ports+=sum(st.var_net.al[g].n_connecting for g in st.var_net.al)
    techs={au.ml_tech for au in st.var_net.au.values()}|{au.al_tech for au in st.var_net.au.values()}
    ck_cost=0.0
    for _ in range(n):
        if techs & {0,1}: ck_cost+=ports*c.ckk_cost_per_port + c.ckk_tech_cost
        if techs & {2,3,4,5,6,7}:
            perf=max([st.var_net.ml[g].perf_x25 for g in used_groups]+[1.0])
            ck_cost+=ports*c.ckp_cost_per_port + perf*c.ckp_cost_per_perf
    parts['switches']=ck_cost
    # БС: антенна + ПП (стоимость ПП не нормирована в const — принята равной стоимости антенны за м? используем 0 + антенна)
    bs_cost=0.0
    for b in st.bs.stations:
        bs_cost+=c.bs_antenna_cost_per_m*st.var_po.bs_antenna_h_m
        if st.var_po.bs_energy_gain_db>0: bs_cost+=st.var_po.bs_cost_per_db*st.var_po.bs_energy_gain_db
        if st.var_po.mt_energy_gain_db>0: bs_cost+=c.mt_cost_per_db*st.var_po.mt_energy_gain_db
    parts['base_stations']=bs_cost
    parts['total']=sum(parts.values())
    parts['allowed']=c.allowed_cost; parts['within_allowed']=parts['total']<=c.allowed_cost
    return parts

# ---------------------------------------------------------------- netsw.rez
def _fmt(x,d=6):
    if x>=999999: return '999999.00000'[:12]
    return f'{x:.{d}f}'

def rez_text(st, met=None, routes=None, cost=None):
    met=met or structure_metrics(st); routes=routes or all_routes(st,met); cost=cost or network_cost(st,met)
    L=[]
    L.append('Результаты расчета сетевых характеристик')
    L.append('-'*80)
    L.append('Параметры структуры:')
    rows=[(met['n_uk'],'Количество узлов коммутации (УК)'),(met['n_ml'],'Количество магистральных линий (МЛ)'),
          (met['ml_total_km'],'Суммарная длина магистральных линий (км)'),(met['min_connectivity'],'Минимальная обеспеченная связность'),
          (met['max_retx'],'Максимальное количество ретрансляций'),(met['al_total_km'],'Суммарная длина абонентских линий (АЛ) (км)'),
          (met['ml_lengths_km'] and max(max(r) for r in met['ml_lengths_km']),'Максимальная длина (интервала) МЛ (км)'),
          (met['al_max_km'],'Максимальная длина АЛ между абонентским пунктом (АП) и УК (км)'),
          (met['bs_al_max_km'],'Максимальная длина АЛ между базовой станцией (БС) и УК (км)'),
          (met['radio_max_km'],'Максимальная длина радиолинии между своей БС и подвижным объектом (ПО) (км)'),
          (met['radio_min_interf_km'],'Минимальная длина радиолинии между мешающей БС и подвижным объектом (ПО) (км)'),
          (met['max_ml_per_uk'],'Максимальное количество МЛ, пдключенных к одному УК'),
          (met['max_ap_per_uk'],'Максимальное количество АП, пдключенных через АЛ к одному УК'),
          (met['max_bs_per_uk'],'Максимальное количество БС, пдключенных через АЛ к одному УК'),
          (met['max_mobile_per_bs'],'Максимальное количество ПА в зоне обслуживания одной БС'),
          (met['max_fixed_per_bs'],'Максимальное количество ФА в зоне обслуживания одной БС')]
    for v,label in rows: L.append(f'{v:>8} - {label}')
    L.append('-'*80)
    L.append('Матрица длин одноинтервальных МЛ')
    for row in met['ml_lengths_km']: L.append(' '.join(f'{x:6.1f}' for x in row))
    L.append('Матрица связности УК (количество независимых маршрутов)')
    for row in met['connectivity']: L.append(' '.join(f'{x:2d}' for x in row))
    L.append('-'*80)
    L.append('Таблица требуемых значений показателей качества связи')
    L.append('Маршрут   Вер.ош.     Tc_тр     Tз_тр    P(Tc>Tc_тр)  P(Tз>Tз_тр)  Pотк')
    for r in routes:
        q=r['req']
        L.append(f" {r['route']:<7} {_fmt(q['err'])}   Tc_тр={q['Tc_s']:.3f}  Tз_тр={q['Tz_s']:.5f}  {q['p_tc']:.5f}     {q['p_tz']:.5f}   {q['p_out']:.5f}")
    L.append(f"Допустимая стоимость сети:  {st.const.allowed_cost:.1f} УЕ")
    L.append('-'*80)
    L.append('Таблица расчитанных значений показателей качества связи')
    L.append('Маршрут   Вер.ош.     Tc_ср     Tз_ср    P(Tc>Tc_тр)  P(Tз>Tз_тр)  Pотк')
    for r in routes:
        tc_min=r['Tc_s']/60 if r['Tc_s']<900000 else 999999.0/60*60/60
        # в оригинале Tc для речи/видео — мин, для телекода — сек, при перегрузке печатается 999999(.000 с/.мин в зависимости от типа)
        L.append(f" {r['route']:<7} {_fmt(r['err'])}   Tc={r['Tc_s']:.3f} (с)  Tз={r['Tz_s']:.5f} с  {r['p_tc_exceed']:.5f}     {r['p_tz_exceed']:.5f}   {r['p_out']:.5f}")
    L.append(f"Рассчитанная стоимость сети:    {cost['total']:.0f} УЕ")
    L.append('')
    L.append('Таблица весов путей (хопы)')
    for row in met['hop_dist']: L.append(' '.join(f'{x if x>=0 else 999999:6d}' for x in row))
    L.append('Состав всех путей (номера крайних и промежуточных узлов')
    for row in met['paths']:
        for p in row: L.append('  '+' '.join(str(x) for x in p) if p else '  -')
    return '\n'.join(L)+'\n'
