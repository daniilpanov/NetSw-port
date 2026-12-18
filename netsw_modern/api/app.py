"""FastAPI-сервер NetSw: полное headless-управление расчётным ядром без GUI.

Запуск:  python -m api.app [--headless] [--port 8000] [--variant main|LR6|LR8|union]
Swagger: http://127.0.0.1:8000/docs ; OpenAPI: /openapi.json
"""
import sys, os, json, copy
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from typing import Any, Optional

from core.state import default_state, full_state, load_variant, save_variant, route_detail
from core import calc, radio, control, ip as ipmod, stp, rrl, synth
from core.io_idn import save_state_to_dir

app = FastAPI(title='NetSw — современная реализация', version='1.0.0',
              description='Объединение всех сборок netsw.exe (main/LR6/LR8). '
                          'Полное состояние, расчёты ЛР-1..ЛР-8, параметрические свипы для графиков, '
                          'экспорт .idn/.rez. GUI-режим переключает те же endpoint\'ы (см. README).')

STATE = default_state()
STATE.variant_mode = 'union'

def _err(e): raise HTTPException(status_code=400, detail=str(e))

# ---------------------------------------------------------- служебные модели
class ActionReq(BaseModel):
    params: dict[str, Any] = {}

class SweepReq(BaseModel):
    route: str = 'ПК-ПК'
    vary: dict[str, Any] = {}   # {"const.req.data.intensity_per_hour":[0.001,0.01,...]} или {"au.PC.ml_tech":[...]}
    metric: str = 'err'          # err | Tc_s | Tz_s | p_tc_exceed | p_out

def _set_path(obj, path, value):
    parts=path.split('.'); cur=obj
    for p in parts[:-1]:
        cur = cur[p] if isinstance(cur,dict) else getattr(cur,p)
    last=parts[-1]
    if isinstance(cur,dict): cur[last]=value
    else: setattr(cur,last,value)

def _get_path(obj, path):
    cur=obj
    for p in path.split('.'):
        cur = cur[p] if isinstance(cur,dict) else getattr(cur,p)
    return cur

def _route_au(route):
    return {'ТА-ТА':('TA',None),'СА-СА':('SA',None),'ПК-ПК':('PC',None),'ВА-ВА':('VA',None),
            'МТ-ТА':('TA','MTA'),'МТ-СА':('SA','MSA')}.get(route)

def _sweep_route_value(st, route_name, metric):
    met=calc.structure_metrics(st)
    au,mob=_route_au(route_name)
    r=calc.route_quality(st,met,au,mob)
    return r[metric]

# ---------------------------------------------------------- базовые эндпоинты
@app.get('/', summary='Индекс API')
def index():
    return {'service':'NetSw modern','docs':'/docs','openapi':'/openapi.json',
            'state':'/state','actions':'POST /actions/{name}',
            'modes':['main','LR6','LR8','union']}

@app.get('/state', summary='Полное состояние (JSON, для ИИ-агентов)')
def get_state():
    return full_state(STATE)

@app.get('/state/structure', summary='Параметры структуры и матрицы')
def get_structure():
    fs=full_state(STATE); return {'structure':fs['structure'],'matrices':fs['matrices']}

@app.get('/results', summary='Итоговые показатели качества по 6 маршрутам')
def get_results():
    return {'routes':full_state(STATE)['routes'],'cost':full_state(STATE)['cost']}

@app.get('/results/{route}', summary='Детализация маршрута (стадии очередей, надёжность, сегменты)')
def get_route(route:str):
    try: return route_detail(STATE, route)
    except KeyError: _err(f'unknown route {route}; use ТА-ТА, СА-СА, ПК-ПК, ВА-ВА, МТ-ТА, МТ-СА')

@app.get('/export/netsw.rez', summary='Экспорт netsw.rez (текст CP1251-совместимый)')
def get_rez():
    met=calc.structure_metrics(STATE)
    return PlainTextResponse(calc.rez_text(STATE,met), media_type='text/plain; charset=utf-8')

@app.post('/mode', summary='Переключение режима сборки (union/main/LR6/LR8)')
def set_mode(req:ActionReq):
    m=req.params.get('variant','union')
    if m not in ('main','LR6','LR8','union'): _err('variant must be main|LR6|LR8|union')
    STATE.variant_mode=m
    return full_state(STATE)

@app.post('/state/reset', summary='Сброс к исходным данным по умолчанию (data/default)')
def reset():
    global STATE
    keep=STATE.variant_mode
    STATE=default_state(); STATE.variant_mode=keep
    return full_state(STATE)

@app.post('/variant/load', summary='Загрузить вариант из каталога (имя или путь; пробуется (NAME))')
def variant_load(req:ActionReq):
    global STATE
    name=req.params.get('name') or req.params.get('path')
    if not name: _err('params.name required')
    try: STATE=load_variant(name, req.params.get('base_dir','.'))
    except Exception as e: _err(e)
    STATE.variant_mode=req.params.get('variant_mode', STATE.variant_mode)
    return full_state(STATE)

@app.post('/variant/save', summary='Сохранить вариант в подкаталог (NAME) + netsw.rez')
def variant_save(req:ActionReq):
    name=req.params.get('name')
    if not name: _err('params.name required')
    path=save_variant(STATE,name,req.params.get('base_dir','.'))
    met=calc.structure_metrics(STATE)
    open(os.path.join(path,'netsw.rez'),'w',encoding='cp1251').write(calc.rez_text(STATE,met))
    return {'saved_to':path,'rez':'netsw.rez'}

@app.post('/variant/generate-ap', summary='Расстановка АП по номеру варианта (seed GGGGNN)')
def gen_ap(req:ActionReq):
    seed=int(req.params.get('seed', STATE.ab.seed))
    STATE.ab.seed=seed
    STATE.ab.ap_coords=synth.generate_ap(seed, STATE.ab.n_groups, STATE.ab.n_ap_per_group,
                                         STATE.ab.group_diameter_px, STATE.ab.min_dist_group_px, STATE.ab.min_dist_ap_px)
    return {'seed':seed,'groups':len(STATE.ab.ap_coords)}

# ---------------------------------------------------------- синтез структуры
@app.post('/uk/place-auto', summary='Автоматическое размещение УК по группам АГ (min_sum|min_max)')
def uk_place(req:ActionReq):
    crit=req.params.get('criterion','min_sum')
    coords=[]
    for grp in STATE.ab.ap_coords:
        coords.append(synth.optimal_uk_point(grp,crit))
    STATE.uk.coords=coords
    n=len(coords)
    STATE.uk.adjacency=[[0]*n for _ in range(n)]
    STATE.uk.uu_of_uk=[0]*n; STATE.uk.group_of_uk=[0]*n
    return {'uk_coords_px':coords,'criterion':crit}

@app.post('/uk/move', summary='Переместить УК (drag&drop)')
def uk_move(req:ActionReq):
    i=int(req.params['uk'])-1; x=int(req.params['x']); y=int(req.params['y'])
    if not (0<=i<len(STATE.uk.coords)): _err('bad uk index')
    STATE.uk.coords[i]=(x,y); return {'uk':i+1,'coord':[x,y]}

@app.post('/ml/edge', summary='Добавить/убрать МЛ между двумя УК (ручной синтез)')
def ml_edge(req:ActionReq):
    a=int(req.params['a'])-1; b=int(req.params['b'])-1
    present=req.params.get('present')
    n=len(STATE.uk.coords)
    while len(STATE.uk.adjacency)<n: STATE.uk.adjacency.append([0]*n)
    cur=STATE.uk.adjacency[a][b]
    v=(0 if cur else 1) if present is None else (1 if present else 0)
    STATE.uk.adjacency[a][b]=STATE.uk.adjacency[b][a]=int(v)
    return {'edge':[a+1,b+1],'present':bool(v)}

@app.post('/ml/synth', summary='Автоматический синтез МЛ минимальной длины при заданной связности')
def ml_synth(req:ActionReq):
    k=int(req.params.get('connectivity', STATE.requested_connectivity or 0))
    STATE.requested_connectivity=k
    edges,steps=synth.synth_ml_edges(STATE.uk.coords,k)
    n=len(STATE.uk.coords)
    STATE.uk.adjacency=[[0]*n for _ in range(n)]
    for a,b in edges: STATE.uk.adjacency[a-1][b-1]=STATE.uk.adjacency[b-1][a-1]=1
    STATE.synth_max_steps=steps
    met=calc.structure_metrics(STATE)
    return {'connectivity':k,'edges':edges,'total_steps':steps,'achieved_min_connectivity':met['min_connectivity']}

@app.post('/bs/add', summary='Добавить БС')
def bs_add(req:ActionReq):
    s={'x':int(req.params.get('x',400)),'y':int(req.params.get('y',250)),
       'freq_group':int(req.params.get('freq_group',1)),'number':len(STATE.bs.stations)+1}
    STATE.bs.stations.append(s); return s

@app.post('/bs/move', summary='Переместить БС')
def bs_move(req:ActionReq):
    i=int(req.params['bs'])-1; STATE.bs.stations[i]['x']=int(req.params['x']); STATE.bs.stations[i]['y']=int(req.params['y'])
    return STATE.bs.stations[i]

@app.post('/bs/place-auto', summary='Автоматическое равномерное размещение БС')
def bs_place(req:ActionReq):
    n=int(req.params.get('count',len(STATE.bs.stations) or 1))
    pts=synth.place_bs_uniform(n)
    groups=STATE.bs.stations
    STATE.bs.stations=[{'x':x,'y':y,'freq_group':(groups[i]['freq_group'] if i<len(groups) else 1),'number':i+1} for i,(x,y) in enumerate(pts)]
    return {'stations':STATE.bs.stations}

@app.post('/view', summary='Флаги отображения (панели/линии/зоны/подсеть управления)')
def set_view(req:ActionReq):
    for k,v in req.params.items():
        if hasattr(STATE,k): setattr(STATE,k,bool(v))
    return full_state(STATE)['view']

# ---------------------------------------------------------- параметры
@app.patch('/params', summary='Изменить любой параметр по точечному пути (const./var_net./var_po.)')
def patch_params(req:ActionReq):
    targets={'const':STATE.const,'var_net':STATE.var_net,'var_po':STATE.var_po,'ab':STATE.ab,'uk':STATE.uk,'bs':STATE.bs}
    for path,value in req.params.items():
        root,_,rest=path.partition('.')
        if root not in targets: _err(f'unknown root {root}')
        _set_path(targets[root],rest,value)
    return full_state(STATE)

@app.post('/au', summary='Установить технологию/параметры тракта АУ (ТА/СА/ПК/ВА)')
def set_au(req:ActionReq):
    au=STATE.var_net.au.get(req.params.get('au'))
    if au is None: _err('au must be TA|SA|PC|VA')
    for k,v in req.params.items():
        if k=='au': continue
        setattr(au,k,v)
    return full_state(STATE)

@app.post('/line', summary='Установить параметры линии АЛ/МЛ/АЛ-БС')
def set_line(req:ActionReq):
    kind=req.params.get('kind'); n=int(req.params.get('n',1))
    table={'al':STATE.var_net.al,'ml':STATE.var_net.ml,'bs_al':STATE.var_net.bs_al}.get(kind)
    if table is None or n not in table: _err('kind al|ml|bs_al, n=1..4 (bs_al 1..2)')
    for k,v in req.params.items():
        if k in ('kind','n'): continue
        setattr(table[n],k,v)
    return full_state(STATE)

@app.post('/const', summary='Установить постоянное данное (требования, среды, технологии)')
def set_const(req:ActionReq):
    for path,value in req.params.items(): _set_path(STATE.const,path,value)
    return full_state(STATE)

# ---------------------------------------------------------- свипы (графики ЛР-2/ЛР-4)
@app.post('/sweeps', summary='Параметрический свип: зависимость показателя маршрута от параметра (для графиков)')
def sweep(req:SweepReq):
    global STATE
    if len(req.vary)!=1: _err('vary must contain exactly one parameter path')
    (path,values),=req.vary.items()
    backup=copy.deepcopy(STATE)
    out=[]
    root=path.split('.')[0]
    targets={'const':STATE.const,'var_net':STATE.var_net,'var_po':STATE.var_po}
    for v in values:
        _set_path(targets[root],'.'.join(path.split('.')[1:]),v)
        try: val=_sweep_route_value(STATE,req.route,req.metric)
        except Exception as e: val=None
        out.append({'value':v,'metric':req.metric,'result':val})
    STATE=backup
    return {'route':req.route,'parameter':path,'metric':req.metric,'points':out}

@app.post('/graphs/series', summary='Ряд для графика: переборовка const (интенсивность/вероятность РРЛ)')
def graphs_series(req:ActionReq):
    # совместимость с Form10: аргументы Intensity-PC и Pbit-RRL, функции err/Tc ПК
    param=req.params.get('arg','intensity')
    values=req.params.get('values') or [0.001,0.01,0.1,1,10,100,1000]
    path='const.req.data.intensity_per_hour' if param=='intensity' else 'const.media_ml.1.p_bit_maxlen'
    # для РРЛ-линии МЛ-3 используем среду заданной МЛ ПК
    if param!='intensity':
        media=STATE.var_net.ml[STATE.var_net.au['PC'].ml_group].media
        path=f'const.media_ml.{media}.p_bit_maxlen'
    return sweep(SweepReq(route=req.params.get('route','ПК-ПК'),vary={path:values},metric=req.params.get('func','Tc_s')))

# ---------------------------------------------------------- ЛР-5 IP
@app.get('/ip/network', summary='Адрес сети n.s.0.0 (ЛР-5 п.2)')
def ip_network(s:int=Query(...), sg:int=Query(...)):
    return ipmod.network_info(s,sg)

@app.post('/ip/allocate', summary='Распределить адреса абонентских и магистральных подсетей (ЛР-5 п.3-4)')
def ip_allocate(req:ActionReq):
    s=int(req.params.get('s',1)); sg=int(req.params.get('sg',30))
    order=req.params.get('optimize_order')
    return ipmod.allocate(s,sg,STATE,optimize_order=order)

@app.post('/ip/routing-table', summary='Маршрутно-адресная таблица (МАТ) для УК-N (ЛР-5 п.5-6)')
def ip_routing(req:ActionReq):
    alloc=ipmod.allocate(int(req.params.get('s',1)),int(req.params.get('sg',30)),STATE)
    rt=ipmod.routing_table(STATE,alloc,int(req.params.get('uk',1)))
    rt['aggregated']=ipmod.aggregate_routes(rt['routes'])
    rt['shortest_paths']='\n'.join(f"УК-{i+1}: {' | '.join(' '.join(map(str,p)) for p in row)}" for i,row in enumerate(rt['paths_from']))
    return rt

# ---------------------------------------------------------- ЛР-3 STP/VLAN
@app.post('/stp/compute', summary='STP/RSTP: корневой коммутатор и роли портов (ЛР-3)')
def stp_compute(req:ActionReq):
    edges=req.params.get('edges')
    if edges is None:
        edges=[{'a':a,'b':b,'type':t} for (a,b),t in zip([tuple(e) for e in calc.structure_metrics(STATE)['edges']],['FE']*99)]
    failed=req.params.get('failed_edge')
    return stp.compute_stp(edges,tuple(failed) if failed else None)

@app.post('/stp/vlan', summary='VLAN: транки, серверы VLAN, нагрузка на линии по дереву STP (ЛР-3 п.3-4)')
def stp_vlan(req:ActionReq):
    met=calc.structure_metrics(STATE)
    edges=[{'a':a,'b':b,'type':('1GE' if (a==1 and b==3) else 'FE')} for a,b in [tuple(e) for e in met['edges']]]
    if req.params.get('links'): edges=req.params['links']
    res=stp.compute_stp(edges)
    return stp.vlan_analysis(STATE,res)

# ---------------------------------------------------------- ЛР-8 подсеть управления
@app.post('/control/compute', summary='Подсеть управления: вес всех путей, группы, нагрузки (ЛР-8)')
def control_compute(req:ActionReq):
    if 'uu_nodes' in req.params:
        nodes=[x-1 for x in req.params['uu_nodes']]
        return control.compute_control(STATE,uu_nodes=nodes)
    return control.compute_control(STATE)

@app.post('/control/sweep', summary='R(K) для K=0..N-1 с автоподбором ДУУ (ЛР-8 п.2)')
def control_sweep():
    return {'sweep':control.sweep_k(STATE)}

# ---------------------------------------------------------- ЛР-7 радиосеть
@app.get('/radio/zones', summary='Зоны обслуживания БС и экстремальные расстояния')
def radio_zones():
    return radio.zone_extremes(STATE)

@app.get('/radio/neighbors', summary='Матрица соседних зон при С/П > X')
def radio_neighbors():
    return radio.neighbors_matrix(STATE)

@app.post('/radio/freq-status', summary='Проверка распределения частотных групп (+/X)')
def radio_freq(req:ActionReq):
    if 'freq_groups' in req.params:
        for b,g in zip(STATE.bs.stations,req.params['freq_groups']): b['freq_group']=int(g)
    return radio.freq_assignment_status(STATE)

@app.post('/radio/coloring', summary='Раскраска карты (DSATUR) по матрице запрещённых пар')
def radio_color(req:ActionReq):
    nb=radio.neighbors_matrix(STATE)
    n=len(STATE.bs.stations)
    forb=[[nb['matrix'][i][j]=='X' for j in range(n)] for i in range(n)]
    return radio.color_map(forb)

@app.post('/radio/sweep-base', summary='Подбор базы ШПС: минимальная база 1..64 с выполнением требований')
def radio_base(req:ActionReq):
    backup=STATE.var_po.signal_base; met=calc.structure_metrics(STATE)
    reqs=req.params.get('requirements',{'p_bit':0.01})
    for base in range(1,65):
        STATE.var_po.signal_base=float(base)
        r=calc.route_quality(STATE,met,'TA','MTA')
        if r['err']<=reqs.get('p_bit',0.01):
            STATE.var_po.signal_base=backup
            return {'min_base':base,'p_bit':r['err']}
    STATE.var_po.signal_base=backup
    return {'min_base':None}

# ---------------------------------------------------------- ЛР-6 РРЛ
@app.post('/rrl/calc', summary='Расчёт интервала РРЛ (затухание, надёжность, пригодность)')
def rrl_calc(req:ActionReq):
    ttx=req.params.get('ttx',{}); rrv=req.params.get('rrv',{})
    points=[tuple(p) for p in req.params.get('profile',[])] or [(0,0,0,0),(30,0,0,0)]
    base_ttx={'p_tx_dbw':0,'g_tx_db':30,'beam_tx_deg':1,'loss_tx_db':0,'h_tx_m':30,'sens_dbw':-120,
              'g_rx_db':30,'beam_rx_deg':1,'loss_rx_db':0,'h_rx_m':30,'freq_mhz':2000,
              'req_reliability_pct':99.9,'req_prev_pct':100,'analog_mode':0,'split_ratio':1}
    base_ttx.update(ttx)
    base_rrv={'surface_type':1,'climate_factor':1.47,'k_refr':1.33,'rain_intensity':2,'rain_prob':0.1}
    base_rrv.update(rrv)
    return rrl.interval_calc(base_ttx,base_rrv,points,req.params.get('length_km'))

@app.post('/rrl/sweep', summary='Зависимость Vrv от варьируемого параметра (ЛР-6 п.2.1)')
def rrl_sweep(req:ActionReq):
    ttx={'p_tx_dbw':0,'g_tx_db':30,'loss_tx_db':0,'h_tx_m':30,'sens_dbw':-120,'g_rx_db':30,'loss_rx_db':0,'h_rx_m':30,'freq_mhz':2000,'req_reliability_pct':99.9}
    ttx.update(req.params.get('ttx',{}))
    rrv={'surface_type':1,'climate_factor':1.47,'k_refr':1.33,'rain_intensity':2,'rain_prob':0.1}
    rrv.update(req.params.get('rrv',{}))
    points=[tuple(p) for p in req.params.get('profile',[])] or [(0,0,0,0),(30,0,0,0)]
    return {'points':rrl.sweep_attenuation(ttx,rrv,points,req.params.get('param','freq_mhz'),req.params.get('values',[]))}

@app.post('/rrl/min-antenna', summary='Минимальная высота приёмной антенны (1 м) для пригодности (ЛР-6 п.2.2)')
def rrl_min_ant(req:ActionReq):
    body=rrl_calc(req)
    points=[tuple(p) for p in req.params.get('profile',[])] or [(0,0,0,0),(30,0,0,0)]
    ttx={'p_tx_dbw':0,'g_tx_db':30,'loss_tx_db':0,'sens_dbw':-120,'g_rx_db':30,'loss_rx_db':0,'freq_mhz':2000,'req_reliability_pct':99.9}
    ttx.update(req.params.get('ttx',{}))
    rrv={'surface_type':1,'climate_factor':1.47,'k_refr':1.33,'rain_intensity':2,'rain_prob':0.1}; rrv.update(req.params.get('rrv',{}))
    h=rrl.min_rx_antenna(ttx,rrv,points,float(req.params.get('base_h',70)))
    return {'min_rx_height_m':h,'base_calc':body}

@app.post('/rrl/gradations', summary='Потери надёжности по градациям скорости + средняя скорость (ЛР-6 п.2.2)')
def rrl_grad(req:ActionReq):
    ttx={'p_tx_dbw':0,'g_tx_db':30,'loss_tx_db':0,'h_tx_m':70,'sens_dbw':-120,'g_rx_db':30,'loss_rx_db':0,'h_rx_m':30,'freq_mhz':2000,'req_reliability_pct':99.9}
    ttx.update(req.params.get('ttx',{}))
    rrv={'surface_type':1,'climate_factor':1.47,'k_refr':1.33,'rain_intensity':2,'rain_prob':0.1}; rrv.update(req.params.get('rrv',{}))
    points=[tuple(p) for p in req.params.get('profile',[])] or [(0,0,0,0),(30,0,0,0)]
    grads=req.params.get('gradations') or [
        {'i':1,'rate_mbps':1,'sensitivity_dbw':-120},{'i':2,'rate_mbps':5,'sensitivity_dbw':-118},
        {'i':3,'rate_mbps':10,'sensitivity_dbw':-115},{'i':4,'rate_mbps':20,'sensitivity_dbw':-112},
        {'i':5,'rate_mbps':40,'sensitivity_dbw':-108},{'i':6,'rate_mbps':60,'sensitivity_dbw':-105},
        {'i':7,'rate_mbps':80,'sensitivity_dbw':-102}]
    return rrl.gradation_results(ttx,rrv,points,grads)

# ---------------------------------------------------------- универсальный диспетчер меню (Form1 PopupMenu1)
MENU_ACTIONS={
 'load_structure':'Ввод готовой структуры','set_ap_variant':'Вариант расстановки АП',
 'manual_synth_linear':'Ручной синтез/Линейный','manual_synth_radial':'Ручной синтез/Радиальный',
 'auto_uk_placement':'Автоматический синтез/Размещение УК','auto_connectivity':'Автоматический синтез/Связность',
 'auto_synth_start':'Автоматический синтез/Пуск','auto_bs_placement':'Автоматический синтез/Размещение БС',
 'clear_lines':'Убрать все линии','clear_uk':'Убрать все узлы коммутации','clear_bs':'Убрать все базовые станции',
 'structure_panel':'Параметры структуры','bs_zones':'Карта границ зон доступа СПР','subscriber_lines':'Абонентские линии',
 'grid':'Разметка','redraw':'Перерисовка','help_const':'Справка/Постоянные исходные данные',
 'tech_params_sad':'Выбор сетевых технологий/Параметры САД и ТС (F2)','tech_params_spr':'Выбор сетевых технологий/Параметры СПР (F3)',
 'calc_results':'Расчет сетевых характеристик (F4)','control_mode':'Режим расчетов подсети управления',
 'save_results':'Сохранить результаты','graphs':'Построение графиков',
}

@app.post('/actions/{name}', summary='Действие главного меню NetSw (PopupMenu1) без GUI')
def menu_action(name:str, req:ActionReq):
    if name not in MENU_ACTIONS: _err(f'unknown action {name}; known: {sorted(MENU_ACTIONS)}')
    p=req.params
    if name=='load_structure': return variant_load(ActionReq(params=p))
    if name=='set_ap_variant':
        seed=int(p.get('seed',p.get('variant',STATE.ab.seed)))
        return gen_ap(ActionReq(params={'seed':seed}))
    if name=='auto_uk_placement': return uk_place(ActionReq(params=p))
    if name=='auto_connectivity':
        STATE.requested_connectivity=int(p.get('connectivity',0)); return {'connectivity':STATE.requested_connectivity}
    if name=='auto_synth_start': return ml_synth(ActionReq(params=p))
    if name=='auto_bs_placement': return bs_place(ActionReq(params=p))
    if name=='clear_lines':
        n=len(STATE.uk.coords); STATE.uk.adjacency=[[0]*n for _ in range(n)]; return full_state(STATE)
    if name=='clear_uk':
        STATE.uk.coords=[]; STATE.uk.adjacency=[]; return full_state(STATE)
    if name=='clear_bs':
        STATE.bs.stations=[]; return full_state(STATE)
    if name=='structure_panel':
        STATE.show_structure_panel=bool(p.get('visible',True)); return full_state(STATE)['view']
    if name=='bs_zones':
        STATE.show_bs_zones=bool(p.get('visible',True)); return full_state(STATE)['view']
    if name=='subscriber_lines':
        STATE.show_subscriber_lines=bool(p.get('visible',True)); return full_state(STATE)['view']
    if name=='grid':
        STATE.show_grid=bool(p.get('visible',True)); return full_state(STATE)['view']
    if name=='redraw': return full_state(STATE)
    if name=='help_const':
        return {'const_text':'\n'.join(STATE.raw_const_lines)}
    if name in ('tech_params_sad','tech_params_spr','calc_results','graphs','manual_synth_linear','manual_synth_radial'):
        # окно открывается только в GUI; в headless возвращаем соответствующие данные
        if name=='calc_results': return get_results()
        if name=='graphs': return graphs_series(ActionReq(params=p))
        return {'window':MENU_ACTIONS[name],'params':full_state(STATE)['params']}
    if name=='control_mode':
        if not STATE.control_enabled: _err('control_mode disabled in this variant_mode (use LR8/union)')
        STATE.control_mode=bool(p.get('visible',True))
        return control.compute_control(STATE) if STATE.control_mode else {'control_mode':False}
    if name=='save_results': return variant_save(ActionReq(params=p))
    return {'action':name}

if __name__=='__main__':
    import argparse, uvicorn
    ap=argparse.ArgumentParser(); ap.add_argument('--headless',action='store_true')
    ap.add_argument('--port',type=int,default=8000); ap.add_argument('--host',default='127.0.0.1')
    ap.add_argument('--variant',default='union',choices=['main','LR6','LR8','union'])
    args=ap.parse_args(); STATE.variant_mode=args.variant
    uvicorn.run(app,host=args.host,port=args.port)
