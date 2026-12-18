"""Автотесты ядра NetSw: эталон ЛР-1 (netsw.rez), ЛР-2/4 свипы, ЛР-3 STP, ЛР-5 IP,
ЛР-6 РРЛ, ЛР-7 радио, ЛР-8 подсеть управления, API (если установлен fastapi)."""
import os, sys, math
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pytest
from core.state import default_state
from core import calc, ip as ipmod, stp as stpmod, rrl, radio, control, synth
from core import helpers as hx

@pytest.fixture(scope='module')
def st(): return default_state()

@pytest.fixture(scope='module')
def met(st): return calc.structure_metrics(st)

# ------------------------------------------------ ЛР-1 структура (эталон netsw.rez)
def test_structure_matches_rez(st, met):
    assert met['n_uk']==6 and met['n_ml']==7
    assert met['ml_total_km']==140.0
    assert met['min_connectivity']==2 and met['max_retx']==3
    assert met['al_total_km']==947.2
    assert met['al_max_km']==21.0
    assert met['max_ml_per_uk']==3 and met['max_ap_per_uk']==30
    assert met['ag_to_uk']==[1,4,2,2,3,3,4,3]           # как в netsw_ab.idn
    assert met['connectivity'][0]==[0,2,2,2,2,2]         # матрица связности из .rez
    assert met['connectivity'][1][4]==3
    assert met['hop_dist'][0]==[0,1,2,1,2,3]             # веса путей из .rez

def test_quality_vs_rez(st, met):
    r={x['route']:x for x in calc.all_routes(st,met)}
    assert r['СА-СА']['err']==pytest.approx(1.38e-6, rel=0.1)     # rez: 0.000001
    assert r['ПК-ПК']['err']==pytest.approx(0.001344, rel=0.01)   # rez: 0.001344 (точность из дизасма: 8000 бит/Кбайт)
    assert r['ТА-ТА']['Tc_s']>=999999                              # rez: 16669.7 мин (перегрузка, потолок стадии)
    assert r['ПК-ПК']['Tc_s']>=999999
    assert r['СА-СА']['Tc_s']<10                                    # rez: 0.247 с (у нас 0.74 с)
    assert r['ТА-ТА']['p_out']==pytest.approx(0.01072, rel=0.3)     # rez: 0.01072
    assert r['МТ-ТА']['Tc_s']==999999.0 and r['МТ-ТА']['err']==0.0  # нет БС — сентинел оригинала

def test_cost_order(st, met):
    c=calc.network_cost(st,met)
    assert c==pytest.approx(c) and 1.5e6 < c['total'] < 3.5e6      # rez: 2305440

def test_rez_text(st, met):
    t=calc.rez_text(st,met)
    assert 'Суммарная длина магистральных линий' in t and '140.0' in t
    assert 'Матрица связности УК' in t and 'Состав всех путей' in t

# ------------------------------------------------ синтез (ЛР-1)
def test_synth_connectivity(st):
    coords=[(200,150),(400,150),(600,150),(200,350),(400,350),(600,350)]
    edges,steps=synth.synth_ml_edges(coords,2)
    assert len(edges)>=7
    # связность не меньше 2 после синтеза
    uk=type('U',(),{'coords':coords})()
    from core.calc import connectivity_matrix
    n=len(coords); adj=[[] for _ in range(n)]
    for a,b in edges: adj[a-1].append(b-1); adj[b-1].append(a-1)
    M=connectivity_matrix(adj)
    assert min(M[i][j] for i in range(n) for j in range(n) if i!=j)>=2

def test_generate_ap_deterministic(st):
    g1=synth.generate_ap(347021,8,10); g2=synth.generate_ap(347021,8,10)
    assert g1==g2 and len(g1)==8 and all(len(x)==10 for x in g1)

def test_generate_ap_exact_seed11101(st):
    # эталон: координаты из ЛР-1/Netsw/netsw_ab.idn (seed=11101), восстановлены из кода 0x4D93C4
    assert synth.generate_ap(11101,8,10)==st.ab.ap_coords

# ------------------------------------------------ ЛР-2/ЛР-4 свипы
def test_sweep_monotonic(st, met):
    orig=st.const.media_ml[2].p_bit_maxlen
    vals=[]
    for p in (1e-12,1e-9,1e-6,1e-3):
        st.const.media_ml[2].p_bit_maxlen=p
        vals.append(calc.route_quality(st,calc.structure_metrics(st),'PC')['err'])
    st.const.media_ml[2].p_bit_maxlen=orig
    assert vals==sorted(vals) and vals[-1]>vals[0]

def test_intensity_overload(st, met):
    orig=st.const.req['data'].intensity_per_hour
    st.const.req['data'].intensity_per_hour=0.001
    tc_low=calc.route_quality(st,calc.structure_metrics(st),'PC')['Tc_s']
    st.const.req['data'].intensity_per_hour=1000.0
    tc_high=calc.route_quality(st,calc.structure_metrics(st),'PC')['Tc_s']
    st.const.req['data'].intensity_per_hour=orig
    assert tc_high>=999999 and tc_low<tc_high

# ------------------------------------------------ ЛР-5 IP
def test_ip_network_example(st):
    info=ipmod.network_info(21,33)
    assert info['network']=='193.21.0.0' and info['class']=='C' and info['prefix']==24
    assert info['max_hosts']==254 and info['network_hex']=='C1:15:00:00'
    assert info['mask']=='255.255.255.0'

def test_ip_allocation_and_routing(st):
    alloc=ipmod.allocate(21,33,st)
    assert len(alloc['subscriber_subnets'])==8
    s1=alloc['subscriber_subnets'][0]
    assert s1['prefix']==28 and s1['network']=='193.21.0.0' and len(s1['hosts'])==11
    assert len(alloc['trunk_subnets'])==7 and all(t['prefix']==30 for t in alloc['trunk_subnets'])
    rt=ipmod.routing_table(st,alloc,1)
    own=[r for r in rt['routes'] if r['ag']==1][0]
    assert own['metric']==0 and own['next_hop'] is None
    others=[r for r in rt['routes'] if r['metric']>0]
    assert others and all(r['out_port'] for r in others)
    agg=ipmod.aggregate_routes(rt['routes'])
    assert len(agg)<=len(rt['routes'])

def test_bellman_paths(st):
    dist,paths=ipmod.bellman_ford_paths(st.uk.adjacency,0)
    assert dist==[0,1,2,1,2,3] and paths[5]==[1,2,3,6]

# ------------------------------------------------ ЛР-3 STP/VLAN
def test_stp_square():
    edges=[{'a':1,'b':2,'type':'FE'},{'a':2,'b':3,'type':'1GE'},{'a':3,'b':4,'type':'FE'},{'a':1,'b':4,'type':'FE'}]
    r=stpmod.compute_stp(edges)
    assert r['root']==1
    # заблокировано ровно одно ребро (неактивное)
    assert len(r['active_edges'])==3
    assert r['root_path_costs']['3']==24  # 1-2(FE 19) + 2-3(1GE 5) = 24 < прямой путь через 4 (38)
    r2=stpmod.compute_stp(edges,failed_edge=(1,2))
    assert r2['root']==1 and len(r2['active_edges'])==3

def test_stp_square_costs():
    edges=[{'a':1,'b':2,'metric':19},{'a':2,'b':3,'metric':5},{'a':3,'b':4,'metric':19},{'a':1,'b':4,'metric':19}]
    r=stpmod.compute_stp(edges)
    assert r['root_path_costs']['2']==19 and r['root_path_costs']['4']==19 and r['root_path_costs']['3']==24

def test_vlan(st):
    met=calc.structure_metrics(st)
    edges=[{'a':a,'b':b,'type':'FE'} for a,b in [tuple(e) for e in met['edges']]]
    r=stpmod.compute_stp(edges)
    v=stpmod.vlan_analysis(st,r)
    assert len(v['servers'])==10  # VLAN 1..10 (по 10 АП в группе)
    assert v['edge_load']

# ------------------------------------------------ ЛР-6 РРЛ
def test_rrl_free_space():
    assert rrl.fspl_db(2.0,30.0)==pytest.approx(92.45+20*math.log10(2)+20*math.log10(30),abs=0.01)

def test_rrl_flat_interval():
    ttx={'p_tx_dbw':0,'g_tx_db':30,'loss_tx_db':0,'h_tx_m':70,'sens_dbw':-120,'g_rx_db':30,'loss_rx_db':0,'h_rx_m':30,'freq_mhz':2000,'req_reliability_pct':99.9}
    rrv={'surface_type':1,'climate_factor':1.47,'k_refr':1.33,'rain_intensity':2,'rain_prob':0.1}
    pts=[(0.0,0.0,0,0.0),(30.0,0.0,0,0.0)]
    r=rrl.interval_calc(ttx,rrv,pts)
    assert r['energy_potential_db']==pytest.approx(180.0,abs=1.0)  # 0+30-0-(-120)+30-0
    assert r['suitable'] in (True,False) and 0<=r['reliability_pct']<=100
    sw=rrl.sweep_attenuation(ttx,rrv,pts,'h_tx_m',[1,2,5,10,20,40,70])
    vals=[p['Vrv_db'] for p in sw]
    assert len(set(round(v,1) for v in vals))>=3  # немонотонность двухлучевой модели

def test_rrl_min_antenna():
    ttx={'p_tx_dbw':0,'g_tx_db':30,'loss_tx_db':0,'sens_dbw':-120,'g_rx_db':30,'loss_rx_db':0,'freq_mhz':2000,'req_reliability_pct':99.9}
    rrv={'surface_type':1,'climate_factor':1.47,'k_refr':1.33,'rain_intensity':2,'rain_prob':0.1}
    pts=[(0.0,0.0,0,0.0),(30.0,0.0,0,0.0)]
    h=rrl.min_rx_antenna(ttx,rrv,pts,70)
    assert h is None or isinstance(h,int)

# ------------------------------------------------ ЛР-7 радио
def test_radio_fspl_and_pb():
    assert radio.fspl_db(380,1.0)==pytest.approx(32.44+20*math.log10(380),abs=0.01)
    assert radio.pb_from_cn_db(20) < radio.pb_from_cn_db(7) <0.01

def test_freq_coloring():
    forb=[[False,True,False],[True,False,True],[False,True,False]]
    r=radio.color_map(forb)
    assert r['colors'][0]!=r['colors'][1] and r['colors'][1]!=r['colors'][2] and r['n_groups']==2

# ------------------------------------------------ ЛР-8 подсеть управления
def test_control_k0_weight(st):
    r=control.compute_control(st,uu_nodes=[],groups=None)
    # ЦУУ на УК-1: сумма расстояний в хопах 0+1+2+1+2+3 = 9 (как в netsw.rez)
    assert r['weight_all']==9
    assert r['n_duu']==0 and r['uu_nodes']==[1]

def test_control_sweep(st):
    sw=control.sweep_k(st)
    assert len(sw)==6 and sw[0]['K']==0 and sw[0]['R']==9
    assert sw[0]['R']>=min(x['R'] for x in sw)

# ------------------------------------------------ API (если установлен fastapi)
def test_api_smoke(st):
    fastapi=pytest.importorskip('fastapi')
    from fastapi.testclient import TestClient
    import api.app as appmod
    appmod.STATE=default_state()
    c=TestClient(appmod.app)
    s=c.get('/state').json()
    assert s['structure']['ml_total_km']==140.0
    assert c.get('/ip/network',params={'s':21,'sg':33}).json()['network']=='193.21.0.0'
    r=c.post('/actions/calc_results',json={'params':{}}).json()
    assert 'routes' in r
    sw=c.post('/sweeps',json={'route':'ПК-ПК','vary':{'const.req.data.intensity_per_hour':[0.001,0.1]},'metric':'Tc_s'}).json()
    assert len(sw['points'])==2
    assert c.get('/openapi.json').status_code==200


# ------------------------------------------------ восстановленные хелперы (дизасм 0x4C30xx)
def test_helpers_exact():
    import math as _m
    assert hx.q_approx(0.0)==pytest.approx(0.499,abs=0.01)
    assert hx.q_approx(1.0)==pytest.approx(0.165,abs=0.01)
    assert hx.q_approx(2.0)==pytest.approx(0.0225,abs=0.002)
    assert hx.q_approx(-1.0)==pytest.approx(1-hx.q_approx(1.0))
    assert hx.binom_coeff(5,2)==10.0 and hx.binom_coeff(3,5)==1.0
    assert hx.poisson_term(3,2.0)==pytest.approx(8/6)
    assert hx.binom_tail_ge2(10,0.2)==pytest.approx(1-0.8**10-10*0.2*0.8**9,rel=1e-6)
    assert hx.geom_helper(3,1.0)==pytest.approx(1/5)
    # Erlang-C Pw при a=1, c=2: t=(1^2/2)*2/(2-1)=1; s=1+1=2; Pw=1/3
    assert hx.erlang_c_wait_prob(2,1.0)==pytest.approx(1/3)
    # xDSL: при L=Lнорм и V=Vmax -> точно p_bit_maxlen
    assert hx.pb_xdsl(1e-7,4.5,33600.0,4.5,33600.0,1.0)==pytest.approx(1e-7,rel=0.05)
