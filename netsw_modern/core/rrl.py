"""ЛР-6 ч.2 (RRLTRL_W): интервал РРЛ — затухание (своб. пространство + рельеф:
2-лучевая интерференция / дифракция на клин), надёжность (Виганцс-Барнетт), пригодность.
Эквивалентный радиус Земли: Re*k, k=1.33 (rrv.idn п.16) ≈ 8500 км при q=0."""
import math, re

K_REFR_DEFAULT=1.33; RE_KM=6371.0

def fspl_db(freq_ghz, r_km):
    return 92.45+20*math.log10(freq_ghz)+20*math.log10(max(r_km,1e-9))

def parse_ttx(text):
    """Числа из правого столбца таблицы ТТХ (позиции 1..15)."""
    vals=[]
    for line in text.splitlines():
        if re.search(r'^\s*│\s*\d+\.', line) or '|' in line and re.search(r'\d{1,2}\.', line):
            nums=re.findall(r'-?\d+[.,]\d+', line)
            if nums: vals.append(float(nums[-1].replace(',','.')))
    # запасной вариант: все числа вида X.XXX в конце строк с '│'
    if len(vals)<15:
        vals=[]
        for line in text.splitlines():
            m=re.search(r'(-?\d+[.,]\d+)\s*(?:│|$)', line)
            if m and ('│' in line): vals.append(float(m.group(1).replace(',','.')))
    keys=['p_tx_dbw','g_tx_db','beam_tx_deg','loss_tx_db','h_tx_m','sens_dbw','g_rx_db','beam_rx_deg','loss_rx_db','h_rx_m','freq_mhz','req_reliability_pct','req_prev_pct','analog_mode','split_ratio']
    return {k:(vals[i] if i<len(vals) else 0.0) for i,k in enumerate(keys)}

def parse_rrv(text):
    vals=[]
    for line in text.splitlines():
        m=re.search(r'(-?\d+[.,]\d+)\s*│?\s*$', line.strip())
        if m and '│' in line:
            n=re.search(r'\b(\d{1,2})\.', line)
            if n: vals.append((int(n.group(1)), float(m.group(1).replace(',','.'))))
    d=dict(vals)
    keys={1:'wave_type',2:'surface_type',3:'month',4:'region',5:'rough_type',6:'rough_surface',
          7:'climate_factor',8:'n_refr',9:'grad_refr',10:'rms_height_m',11:'corr_radius_m',
          12:'epsilon',13:'sigma',14:'rain_intensity',15:'rain_prob',16:'k_refr'}
    return {v:d.get(k,0.0) for k,v in keys.items()}

def parse_profile(text):
    """prf.idn: строки 'dist_km height_m surface_code object_height_m' после заголовка."""
    pts=[]; started=False
    for line in text.splitlines():
        nums=re.findall(r'-?\d+[.,]\d+', line.replace(' ',' '))
        toks=line.split()
        if len(toks)>=2:
            try:
                d=float(toks[0].replace(',','.')); h=float(toks[1].replace(',','.'))
                code=int(float(toks[2].replace(',','.'))) if len(toks)>2 else 0
                oh=float(toks[3].replace(',','.')) if len(toks)>3 else 0.0
                if started or (pts and d>pts[-1][0]) or d==0.0:
                    if not pts and d!=0.0: continue
                    started=True
                    if d==0 and pts and pts[-1][0]==0: continue
                    pts.append((d,h,code,oh))
                    if len(pts)>2 and d==0 and h==0: break
                elif d==0.0:
                    started=True; pts.append((d,h,code,oh))
            except ValueError: pass
    # оборвать на завершающем нуле
    out=[]
    for i,p in enumerate(pts):
        out.append(p)
        if i>0 and p[0]==0 and p[1]==0: break
    return out

def _terrain_height(points, x_km):
    if x_km<=points[0][0]: return points[0][1]
    for (x0,h0,_,_),(x1,h1,_,_) in zip(points,points[1:]):
        if x0<=x_km<=x1:
            if x1==x0: return h1
            return h0+(h1-h0)*(x_km-x0)/(x1-x0)
    return points[-1][1]

def interval_calc(ttx, rrv, points, r_km=None):
    """ttx/rrv — dict из parse_*; points — [(dist_km,height_m,code,obj_h)].
    h_tx_m/h_rx_m в ttx задают высоты антенн; пробрасывайте переопределённые значения через копию dict."""
    if not points or len(points)<2:
        points=[(0.0,0.0,0,0.0),((r_km or 30.0),0.0,0,0.0)]
    R = r_km if r_km else points[-1][0]
    if R<=0: R=points[-1][0] or 30.0
    F_mhz=ttx.get('freq_mhz',2000.0); lam_m=300.0/F_mhz  # c/F: 3e8/(F_mhz*1e6)=300/F_mhz м
    k=float(rrv.get('k_refr',K_REFR_DEFAULT)) or K_REFR_DEFAULT
    Req=RE_KM*k
    h1=ttx.get('h_tx_m',30.0); h2=ttx.get('h_rx_m',30.0)
    e1=_terrain_height(points,0.0)+h1; e2=_terrain_height(points,R)+h2
    def bulge(x): return x*(R-x)/(2*Req)*1000.0  # м, подъём земли относительно хорды
    def clearance(x):
        line=e1+(e2-e1)*x/R
        return line-(_terrain_height(points,x)+bulge(x))
    def fresnel_r1(x):
        d1=max(x,1e-6)*1000; d2=max(R-x,1e-6)*1000
        return math.sqrt(lam_m*d1*d2/(d1+d2))
    # тип интервала по просветам (правило (5) Met_RRL): критический просвет 0.6*r1
    xs=[R*i/200 for i in range(201)]
    closed=any(clearance(x)<0 for x in xs)
    open_=all(clearance(x)>=0.6*fresnel_r1(x) for x in xs)
    itype=1 if open_ else (3 if closed else 2)
    # --- Vрел ---
    if itype==1:
        # открытый: двухлучевая модель (прямой + отражённый, Gamma~-1 у поверхности)
        delta=2*e1*e2/(R*1000.0)  # разность хода, м (приближение дальней зоны с учётом высот антенн над хордой)
        s=math.sin(math.pi*delta/lam_m)
        v_rel=-20*math.log10(abs(2*s)) if s!=0 else 60.0
        v_rel=max(-6.0,min(v_rel,60.0))
        details={'delta_m':delta}
    else:
        # полузакрытый/закрытый: дифракция на клин (ITU-R P.526, J(v)), берём наихудшее препятствие
        best=None
        for x in xs:
            cl=clearance(x)
            if cl<0.6*fresnel_r1(x):
                v=-cl/fresnel_r1(x)*math.sqrt(2)  # параметр v: h*sqrt(2/(lam)*... ) — через относительный просвет
                # точный v по ITU: v = h_sub * sqrt(2*(d1+d2)/(lam*d1*d2)), h_sub = -clearance при cl<0; для полупросвета — эквивалентно
                d1=max(x,1e-6)*1000; d2=max(R-x,1e-6)*1000
                h_sub=-cl
                vv=h_sub*math.sqrt(2*(d1+d2)/(lam_m*d1*d2)) if d1*d2>0 else 0.0
                if vv>-0.78:
                    J=6.9+20*math.log10(math.sqrt((vv-0.1)**2+1)+vv-0.1) if vv>0.1 else 0.0
                else: J=0.0
                if best is None or J>best[0]: best=(J,x,vv)
        v_rel=best[0] if best else 0.0
        details={'worst_obstacle_km':best[1] if best else None,'v_param':best[2] if best else None}
    v_free=fspl_db(F_mhz/1000.0,R)
    # дождь (упрощение ITU-R P.838 для F>10 ГГц; ниже 10 — пренебрежим)
    v_rain=0.0
    if F_mhz>10000:
        rain=rrv.get('rain_intensity',0.0) or 0.0
        # k, alpha (горизонт. поляризация, грубая интерполяция таблицы P.838)
        k_r=0.08*(F_mhz/10000.0)**1.5; alpha=1.2
        gamma=k_r*(rain**alpha) if rain>0 else 0.0
        v_rain=gamma*R*0.5
    v_total=v_free+v_rel+v_rain
    B=ttx.get('p_tx_dbw',0)+ttx.get('g_tx_db',0)-ttx.get('loss_tx_db',0)-ttx.get('sens_dbw',-120)+ttx.get('g_rx_db',0)-ttx.get('loss_rx_db',0)
    margin=B-v_total
    # --- надёжность: потери Виганцса-Барнетта, %
    surface=rrv.get('surface_type',1)
    a_factor={1:1.0,2:4.0,3:0.25,4:1.0}.get(int(surface) if surface else 1,1.0)
    climate=rrv.get('climate_factor',1.0) or 1.0
    b_factor=climate
    T_int=6e-7*a_factor*b_factor*(F_mhz/1000.0)*(R**3)*(10**(-margin/10.0))
    if margin<0:
        # по Met_RRL: при q<0 lg -> lg(H): потери = 100 - H, H оценивается той же формулой как «хорошее» время... применяем насыщение
        T_int=min(99.999, max(T_int, 50.0))
    T_int=min(T_int,99.9999)
    # дождь: экспоненциальное распределение превышения (Met_RRL)
    p_rain=rrv.get('rain_prob',0.0) or 0.0
    if v_rain>0 and margin>0:
        T_rain_pct=p_rain*100*math.exp(-margin/max(v_rain,1e-9))
    elif F_mhz>10000 and p_rain:
        T_rain_pct=p_rain*100*0.01
    else: T_rain_pct=0.0
    T_loss=min(100.0,T_int+T_rain_pct)
    H=100.0-T_loss
    req=ttx.get('req_reliability_pct',99.9)
    return {'suitable':bool(H>=req and margin>=0),'reliability_pct':H,'required_pct':req,
            'loss_pct':T_loss,'loss_interference_pct':T_int,'loss_rain_pct':T_rain_pct,
            'fade_margin_db':margin,'attenuation_total_db':v_total,'attenuation_free_db':v_free,
            'attenuation_terrain_db':v_rel,'attenuation_rain_db':v_rain,
            'energy_potential_db':B,'median_signal_dbw':ttx.get('sens_dbw',-120)+margin,
            'interval_type':itype,'interval_type_name':{1:'открытый',2:'полуоткрытый/полузакрытый',3:'закрытый'}[itype],
            'length_km':R,'freq_mhz':F_mhz,'earth_radius_km':Req,'details':details,
            'min_clearance_rel':min(clearance(x)/fresnel_r1(x) for x in xs)}

def min_rx_antenna(ttx, rrv, points, base_h):
    """Минимальная высота приёмной антенны (шаг 1 м от 0), при которой интервал пригоден."""
    for h in range(0,1001):
        t=dict(ttx); t['h_rx_m']=float(h); t['h_tx_m']=float(base_h)
        if interval_calc(t,rrv,points)['suitable']: return h
    return None

def gradation_results(ttx, rrv, points, gradations):
    """gradations: [{i, modulation, code_rate, rate_mbps, sensitivity_dbw}].
    Возвращает потери Пi и среднюю скорость Cср = sum Ci*(Пi-П_{i+1})/100, П_{n+1}=100."""
    out=[]
    for g in gradations:
        t=dict(ttx); t['sens_dbw']=g['sensitivity_dbw']
        r=interval_calc(t,rrv,points)
        out.append({**g,'loss_pct':r['loss_pct'],'reliability_pct':r['reliability_pct'],'suitable':r['suitable'],'fade_margin_db':r['fade_margin_db']})
    c_avg=0.0
    for i,g in enumerate(out):
        nxt=out[i+1]['loss_pct'] if i+1<len(out) else 100.0
        c_avg+=g['rate_mbps']*max(0.0,(nxt-g['loss_pct']))/100.0 if False else g['rate_mbps']*(g['reliability_pct']-(100-nxt))/100.0
    # классика: Cср = Σ Ci * (H_i - H_{i+1})/100 при H_{n+1}=0 — эквивалентная форма ниже пересчитана корректно:
    c_avg=0.0
    for i,g in enumerate(out):
        h_next=out[i+1]['reliability_pct'] if i+1<len(out) else 0.0
        c_avg+=g['rate_mbps']*max(0.0,g['reliability_pct']-h_next)/100.0
    return {'gradations':out,'avg_rate_mbps':c_avg}

def sweep_attenuation(ttx, rrv, points, param, values):
    """ЛР-6 п.2.1: перебор параметра ('freq_mhz'|'length_km'|'h_tx_m'|'h_rx_m')."""
    out=[]
    for v in values:
        t=dict(ttx); kw={}
        if param=='length_km': kw['r_km']=v
        elif param in t: t[param]=v
        else: t['freq_mhz']=v
        r=interval_calc(t,rrv,points,**kw)
        out.append({'param':param,'value':v,'Vrv_db':r['attenuation_total_db'],
                    'Vfree_db':r['attenuation_free_db'],'Vrel_db':r['attenuation_terrain_db'],
                    'type':r['interval_type'],'suitable':r['suitable']})
    return out
