"""Радиоканал СПР: зоны БС (Вороного), C/(Ш+П), Pош.бит, матрицы соседей/частот, раскраска."""
import math
from .model import PX_KM

def fspl_db(freq_mhz, r_km):
    if r_km<=0: r_km=1e-6
    return 32.44+20*math.log10(freq_mhz)+20*math.log10(r_km)

def erfc(x): return math.erfc(x)
def pb_from_cn_db(cn_db):
    # Оригинал использует Q-аппроксимацию 0x4C3188 (0.641*exp(-0.443*(x+0.75)^2));
    # Pb = Q(sqrt(2*Eb/N0)) при C/N как Eb/N0 в полосе канала.
    from .helpers import q_approx
    return q_approx(math.sqrt(2*10**(cn_db/10.0)))

def noise_dbw(bitrate_bps, noise_factor):
    return -174.0+10*math.log10(max(bitrate_bps,1.0))+10*math.log10(max(noise_factor,1e-9))

def _bs_xy(b): return (b['x']*PX_KM, b['y']*PX_KM)

def zone_of(point_km, stations):
    best=None; bd=1e18
    for i,b in enumerate(stations):
        d=math.hypot(point_km[0]-b['x']*PX_KM, point_km[1]-b['y']*PX_KM)
        if d<bd: bd=d; best=i
    return best

def zone_extremes(st, step_px=8):
    stations=st.bs.stations
    if not stations: return {'max_own_km':0.0,'min_interf_km':0.0,'zones':[]}
    own_max=[0.0]*len(stations); interf_min=[None]*len(stations)
    for yy in range(0,501,step_px):
        for xx in range(0,801,step_px):
            px,py=xx*PX_KM,yy*PX_KM
            zi=zone_of((px,py),stations); b=stations[zi]
            d_own=math.hypot(px-b['x']*PX_KM,py-b['y']*PX_KM)
            own_max[zi]=max(own_max[zi],d_own)
            for j,other in enumerate(stations):
                if j!=zi and other['freq_group']==b['freq_group']:
                    d=math.hypot(px-other['x']*PX_KM,py-other['y']*PX_KM)
                    if interf_min[zi] is None or d<interf_min[zi]: interf_min[zi]=d
    vals=[v for v in interf_min if v is not None]
    return {'max_own_km':max(own_max),'min_interf_km':min(vals) if vals else 0.0,
            'zones':[{'bs':i+1,'max_radius_km':own_max[i],'min_interf_km':interf_min[i]} for i in range(len(stations))]}

def _link_cn_db(st, kind, r_km, interf_km=None):
    """Отношение сигнал/(шум+помеха), дБ, для направления МТ<->БС (kind MTA/MSA)."""
    vp=st.var_po; c=st.const
    if kind=='MTA':
        p_tx_dbw=10*math.log10(max(vp.mt_power_w,1e-12)); g_tx=c.mt_antenna_gain_db; g_rx=c.bs_antenna_gain_db
        noise_f=vp.bs_noise; rate=vp.radio_speed_ta_kbps*1000
        extra_gain=vp.bs_energy_gain_db
    else:
        p_tx_dbw=10*math.log10(max(vp.bs_power_w,1e-12)); g_tx=c.bs_antenna_gain_db; g_rx=c.mt_antenna_gain_db
        noise_f=vp.mt_noise; rate=vp.radio_speed_sa_kbps*1000
        extra_gain=vp.mt_energy_gain_db
    sig=p_tx_dbw+g_tx+g_rx-fspl_db(vp.avg_freq_mhz,r_km)+extra_gain
    # энергетический выигрыш устройств достоверности добавляется к сигналу (дБ)
    noise=noise_dbw(rate,noise_f)
    interf_dbw=None
    if interf_km:
        # помеха от БС той же частоты: мощность БС, усиление антенн БС/МТ
        p_i=10*math.log10(max(vp.bs_power_w,1e-12))+c.bs_antenna_gain_db+g_rx-fspl_db(vp.avg_freq_mhz,interf_km)+vp.bs_energy_gain_db
        interf_dbw=p_i
        if vp.signal_base and vp.signal_base>1:
            p_i-=10*math.log10(vp.signal_base)
            interf_dbw=p_i
    if interf_dbw is not None:
        np_dbw=10*math.log10(10**(noise/10)+10**(interf_dbw/10))
    else:
        np_dbw=noise
    return sig-np_dbw, sig, noise, interf_dbw

def radio_p_bit(st, r_km, kind='MTA', interf_km=None):
    cn,sig,noise,interf=_link_cn_db(st,kind,r_km,interf_km)
    return pb_from_cn_db(cn), {'C_N_db':cn,'signal_dbw':sig,'noise_dbw':noise,'interf_dbw':interf,
                                'freq_mhz':st.var_po.avg_freq_mhz,'r_km':r_km}

def neighbors_matrix(st, step_px=10):
    """Матрица соседних зон: 'X' если в худшей точке зоны i (ближе к БС j) C/I < требуемого."""
    stations=st.bs.stations; n=len(stations); req=st.const.radio_req_ci_db
    if n==0: return {'matrix':[],'req_db':req,'distances_km':[]}
    # минимальное расстояние от точки зоны i до БС j (для всех пар)
    mind=[[None]*n for _ in range(n)]; maxown=[0.0]*n
    for yy in range(0,501,step_px):
        for xx in range(0,801,step_px):
            px,py=xx*PX_KM,yy*PX_KM; zi=zone_of((px,py),stations)
            maxown[zi]=max(maxown[zi],math.hypot(px-stations[zi]['x']*PX_KM,py-stations[zi]['y']*PX_KM))
            for j,b in enumerate(stations):
                if j==zi: continue
                d=math.hypot(px-b['x']*PX_KM,py-b['y']*PX_KM)
                if mind[zi][j] is None or d<mind[zi][j]: mind[zi][j]=d
    mat=[]
    for i in range(n):
        row=[]
        for j in range(n):
            if i==j: row.append(f'{maxown[i]:.1f}'); continue
            d=mind[i][j]
            # C/I в точке: свой сигнал (расстояние до своей БС в этой точке неизвестно точно;
            # используем наихудшую оценку: сигнал на границе зоны ~ по расстоянию до своей БС,
            # приближённо равному половине расстояния между БС — консервативно берём d_own по сетке ниже)
            row.append('X' if d is not None else '')
        mat.append(row)
    # уточнённая проверка по сетке: C/I = Pсобств - Pпом в каждой точке зоны
    bad=[[False]*n for _ in range(n)]
    vp=st.var_po; c=st.const
    p_bs=10*math.log10(max(vp.bs_power_w,1e-12))+c.bs_antenna_gain_db
    for yy in range(0,501,step_px):
        for xx in range(0,801,step_px):
            px,py=xx*PX_KM,yy*PX_KM; zi=zone_of((px,py),stations)
            d_own=math.hypot(px-stations[zi]['x']*PX_KM,py-stations[zi]['y']*PX_KM)
            sig=p_bs-fspl_db(vp.avg_freq_mhz,max(d_own,1e-6))
            for j,b in enumerate(stations):
                if j==zi: continue
                d=math.hypot(px-b['x']*PX_KM,py-b['y']*PX_KM)
                interf=p_bs-fspl_db(vp.avg_freq_mhz,max(d,1e-6))
                if vp.signal_base and vp.signal_base>1: interf-=10*math.log10(vp.signal_base)
                if sig-interf < req: bad[zi][j]=True
    mat2=[]
    for i in range(n):
        row=[]
        for j in range(n):
            row.append(f'{maxown[i]:.1f}' if i==j else ('X' if bad[i][j] else ''))
        mat2.append(row)
    dists=[[round(math.hypot((stations[i]['x']-stations[j]['x'])*PX_KM,(stations[i]['y']-stations[j]['y'])*PX_KM),1) for j in range(n)] for i in range(n)]
    return {'matrix':mat2,'req_db':req,'distances_km':dists,'max_radius_km':maxown}

def freq_assignment_status(st):
    """Проверка таблицы распределения частотных групп: '+' допустимо, 'X' запрещено (по матрице соседей)."""
    nb=neighbors_matrix(st)
    stations=st.bs.stations; n=len(stations)
    status=[]
    for i in range(n):
        row=[]
        for j in range(n):
            if i==j: row.append('+'); continue
            same=stations[i]['freq_group']==stations[j]['freq_group']
            forbidden = same and nb['matrix'][i][j]=='X'
            row.append('X' if forbidden else '+')
        status.append(row)
    return {'status':status,'neighbors':nb,
            'valid': all(s=='+' for row in status for s in row)}

def color_map(forbidden, n_groups_hint=None):
    """DSATUR-раскраска графа запрещённых пар (аналог «Раскраска карты.exe»).
    forbidden: NxN bool — пары, которым нельзя одинаковую группу."""
    n=len(forbidden)
    color=[-1]*n; sat=[set() for _ in range(n)]
    uncolored=set(range(n))
    while uncolored:
        # вершина с макс. насыщением, затем макс. степенью
        v=max(uncolored, key=lambda x:(len(sat[x]), sum(1 for y in range(n) if forbidden[x][y] and y in uncolored), -x))
        used={color[u] for u in range(n) if forbidden[v][u] and color[u]>=0}
        c=0
        while c in used: c+=1
        color[v]=c; uncolored.discard(v)
        for u in range(n):
            if forbidden[v][u] and color[u]<0: sat[u].add(c)
    return {'colors':color,'n_groups':(max(color)+1 if color else 0), 'groups':[c+1 for c in color]}

def radio_outage_prob(st, margin_db):
    """P.потерь в РК (Приложение 4): Qapprox(запас_дБ / sigma), sigma из const (обычно 3 дБ).
    Если sigma<=0 — оригинал пропускает Q-вызов (пропадание канала не учитывается -> 0)."""
    from .helpers import q_approx
    sigma=st.const.radio_sigma_db
    if sigma<=0: return 0.0
    return q_approx(margin_db/sigma)

def radio_results(st, met=None):
    ze=zone_extremes(st)
    rmax=met['radio_max_km'] if met else ze['max_own_km']
    out={}
    for kind in ('MTA','MSA'):
        pb,info=radio_p_bit(st,rmax,kind)
        out[kind]={'p_bit':pb,'info':info}
    return out
