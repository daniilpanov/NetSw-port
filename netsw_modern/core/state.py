"""Агрегация состояния: загрузка/сохранение вариантов, полная JSON-сериализация для API."""
import os, json
from dataclasses import asdict
from .model import *
from .io_idn import load_state_from_dir, save_state_to_dir
from . import calc

def default_state():
    here=os.path.dirname(os.path.abspath(__file__))
    d=os.path.join(here,'..','data','default')
    return load_state_from_dir(d)

def load_variant(name_or_dir, base_dir='.'):
    """Вариант в оригинале: подкаталог '(NAME)' в рабочем каталоге; здесь — любой каталог с .idn."""
    cands=[name_or_dir, os.path.join(base_dir,f'({name_or_dir})'), os.path.join(base_dir,name_or_dir)]
    for c in cands:
        if os.path.isdir(c) and os.path.exists(os.path.join(c,'const.idn')):
            return load_state_from_dir(c, name=name_or_dir)
    raise FileNotFoundError(f'variant not found: {name_or_dir} (tried {cands})')

def save_variant(st, name, base_dir='.'):
    path=os.path.join(base_dir,f'({name})')
    save_state_to_dir(st,path)
    st.name=name
    return path

def _clean(o):
    if isinstance(o,dict): return {k:_clean(v) for k,v in o.items() if k not in ('raw_const_lines','raw_varnet_lines','timeliness')}
    if isinstance(o,(list,tuple)): return [_clean(x) for x in o]
    if isinstance(o,float) and (o!=o or o in (float('inf'),float('-inf'))): return str(o)
    return o

def full_state(st):
    met=calc.structure_metrics(st)
    routes=calc.all_routes(st,met)
    slim_routes=[]
    for r in routes:
        slim_routes.append({k:r[k] for k in ('route','err','err_unit','Tc_s','Tz_s','p_tc_exceed','p_tz_exceed','p_out','ok')})
    return {
        'name':st.name,'variant_mode':st.variant_mode,
        'features':{'graphs':st.graphs_enabled,'control_subnet':st.control_enabled},
        'structure':{k:met[k] for k in ('n_uk','n_ml','ml_total_km','min_connectivity','max_retx','al_total_km','al_max_km',
                                         'bs_al_max_km','radio_max_km','radio_min_interf_km','max_ml_per_uk','max_ap_per_uk',
                                         'max_bs_per_uk','max_mobile_per_bs','max_fixed_per_bs','ag_to_uk','bs_to_uk','edges')},
        'matrices':{'ml_lengths_km':met['ml_lengths_km'],'connectivity':met['connectivity'],'hop_dist':met['hop_dist'],'paths':met['paths']},
        'routes':slim_routes,
        'cost':calc.network_cost(st,met),
        'params':_clean(asdict({'const':st.const,'var_net':st.var_net,'var_po':st.var_po,
                                'ab':st.ab,'uk':st.uk,'bs':st.bs})),
        'view':{'show_structure_panel':st.show_structure_panel,'show_subscriber_lines':st.show_subscriber_lines,
                'show_bs_zones':st.show_bs_zones,'show_grid':st.show_grid,'control_mode':st.control_mode,
                'requested_connectivity':st.requested_connectivity},
    }

def route_detail(st, route_name):
    met=calc.structure_metrics(st)
    for r in calc.all_routes(st,met):
        if r['route']==route_name: return _clean(r | {'structure':{k:met[k] for k in ('n_uk','n_ml','al_max_km','max_retx','min_connectivity')}})
    raise KeyError(route_name)
