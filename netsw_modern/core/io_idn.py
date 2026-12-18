"""Чтение/запись .idn файлов NetSw (CP1251, позиционный формат).

Оригинал читает числа по порядку строк, игнорируя текст после '-';
поэтому запись сохраняет шаблонные строки с заменой числовых токенов.
Раскладка строк const.idn/var_net.idn зафиксирована по файлам ЛР-1 (см. LOGIC_SPEC).
"""
import os, re
from .model import *

ENC = 'cp1251'

def _lines(path):
    with open(path, encoding=ENC) as f: return f.read().splitlines()
def _nums(line):
    head = re.split(r'\s+-\s+', line, maxsplit=1)[0]
    out=[]
    for tok in head.replace(',','.').split():
        try: out.append(float(tok))
        except ValueError: pass
    return out
def _num(lines, i, default=0.0, tok=0):
    if i>=len(lines): return default
    ns=_nums(lines[i])
    return ns[tok] if tok < len(ns) else default
def _set_tok(lines, i, tok, val):
    """Заменить tok-й числовой токен в начале строки i (до '-'), сохранив хвост."""
    if i>=len(lines): return
    line=lines[i]
    dash=line.find('-')
    head, tail = (line[:dash], line[dash:]) if dash>=0 else (line,'')
    fmt = (lambda v: str(int(v))) if float(val)==int(val) and abs(val)<1e7 else (lambda v: ('%g'%v))
    parts=head.split()
    if tok>=len(parts): parts += ['0']*(tok-len(parts)+1)
    parts[tok]=fmt(val)
    lines[i]=' '.join(parts)+(' '+tail if tail else '')

# ---------------------------------------------------------------- const.idn
def parse_const(lines):
    c=ConstData(); c.__dict__['has_ctrl_section']=False
    def req(start, n, minutes):
        r=Requirement()
        r.msg_volume=_num(lines,start); r.intensity_per_hour=_num(lines,start+1)
        r.t_delivery_req=_num(lines,start+2); r.is_minutes=minutes
        if n==7: r.t_delay_req_s=_num(lines,start+3); r.p_err_req=_num(lines,start+4)
        elif n==5: r.p_err_req=_num(lines,start+3)
        r.p_t_delivery_req=_num(lines,start+n-2); r.p_t_delay_req=_num(lines,start+n-1) if n==7 else 0.0
        return r
    c.req['speech']=req(4,7,True); c.req['telecode']=req(12,5,False)
    c.req['data']=req(18,5,True);   c.req['video']=req(24,7,True)
    c.p_no_link_req=_num(lines,32,0.01)
    for k,base in ((1,36),(2,42),(3,48)):
        m=MediaML(name=MEDIA_NAMES[k]); m.max_speed_mbps=_num(lines,base)
        m.p_bit_maxlen=_num(lines,base+1); m.norm_length_km=_num(lines,base+2)
        m.p_fail_per_km=_num(lines,base+3); m.cost_per_km_mbps=_num(lines,base+4,0)
        m.cost_kit=_num(lines,base+4,0,1); c.media_ml[k]=m
    for k,base in zip(range(4,11),(56,62,68,74,80,86,92)):
        m=MediaAL(name=MEDIA_NAMES[k]); m.max_speed_mbps=_num(lines,base)
        m.p_bit_maxlen=_num(lines,base+1); m.norm_length_km=_num(lines,base+2)
        m.p_fail_kit=_num(lines,base+3); m.cost_kit=_num(lines,base+4); c.media_al[k]=m
    c.cable_atten_db_km=_num(lines,99,1.0); c.cable_cost_per_km=_num(lines,100,10.0)
    c.ta_speed_kbps=_num(lines,104,64); c.ta_max_compression_db=_num(lines,105,18)
    c.ta_cost=_num(lines,106,50); c.ta_cost_per_db=_num(lines,107,10)
    c.sa_cost=_num(lines,109,30); c.pc_cost=_num(lines,111,500)
    c.va_speed_kbps=_num(lines,113,144000); c.va_max_compression_db=_num(lines,114,40)
    c.va_cost=_num(lines,115,1000); c.va_cost_per_db=_num(lines,116,20)
    mt=[118,119,120,121,122,123,124,125,126,127]
    (c.mt_max_power_w,c.mt_antenna_gain_db,c.mt_antenna_h_m,c.mt_noise_min,c.mt_max_speed_kbps,
     c.mt_freq_min_mhz,c.mt_freq_max_mhz,c.mt_energy_gain_max_db,c.mt_cost_per_db,c.mt_cost_energy_potential)=[ _num(lines,i) for i in mt]
    bs=[129,130,131,132,133,134,135,136,137,138,139,140,141,142,143]
    (c.bs_max_power_w,c.bs_antenna_gain_db,c.bs_mast_max_m,c.bs_noise_min,c.bs_max_speed_kbps,
     c.bs_freq_min_mhz,c.bs_freq_max_mhz,c.bs_energy_gain_max_db,c.bs_cost_per_db,c.bs_cost_energy_potential,
     c.bs_antenna_cost_per_m)=[_num(lines,i) for i in bs[:11]]
    c.bs_max_transceivers=int(_num(lines,140,20)); c.bs_p_fail_transceiver=_num(lines,141,0.0005)
    c.bs_p_fail_antenna=_num(lines,142,0.0001); c.bs_freq_band_cost=_num(lines,143,10)
    c.ckk_max_ports=_num(lines,147); c.ckk_max_speed_gbps=_num(lines,148); c.ckk_p_fail=_num(lines,149)
    c.ckk_cost_per_port=_num(lines,150); c.ckk_tech_cost=_num(lines,151)
    c.ckp_max_ports=_num(lines,153); c.ckp_max_speed_gbps=_num(lines,154); c.ckp_p_fail=_num(lines,155)
    c.ckp_cost_per_port=_num(lines,156); c.ckp_max_perf_mb_s=_num(lines,157); c.ckp_max_mem_kb=_num(lines,158)
    c.ckp_cost_per_perf=_num(lines,159); c.ckp_cost_per_mem_mb=_num(lines,160)
    def tech(base, fields):
        # fields: список (атрибут, смещение, токен)
        t=TechConst()
        for attr,off,tok in fields: setattr(t,attr,_num(lines,base+off,0,tok))
        return t
    c.tech['X25']=tech(164,[('frame_hdr_bytes',0,0),('packet_hdr_bytes',1,0),('min_packet_info',2,0),
                            ('max_frame_info',3,0),('max_packet_info',4,0),('crc_bits',5,0),('cost',6,0)])
    c.tech['FR']=tech(172,[('frame_hdr_bytes',0,0),('min_frame_info',1,0),('max_frame_info',2,0),('crc_bits',3,0),('cost',4,0)])
    c.tech['AAL1']=tech(178,[('frame_hdr_bytes',0,0),('min_frame_info',1,0),('max_frame_info',2,0),
                             ('detect_info_bits',3,0),('detect_hdr_bits',4,0),('cost',5,0)])
    c.tech['AAL2']=tech(185,[('frame_hdr_bytes',0,0),('min_frame_info',1,0),('max_frame_info',2,0),
                             ('crc_bits',3,0),('detect_hdr_bits',4,0),('cost',5,0)])
    c.tech['AAL34']=tech(192,[('frame_hdr_bytes',0,0),('packet_hdr_bytes',1,0),('min_frame_info',2,0),
                              ('max_frame_info',3,0),('max_packet_info',4,0),('crc_bits',5,0),('detect_hdr_bits',6,0),('cost',7,0)])
    c.tech['AAL5']=tech(201,[('frame_hdr_bytes',0,0),('packet_hdr_bytes',1,0),('min_frame_info',2,0),
                             ('max_frame_info',3,0),('max_packet_info',4,0),('crc_bits',5,0),('detect_hdr_bits',6,0),('cost',7,0)])
    tcp=TechConst(); tcp.frame_hdr_bytes=_num(lines,210,20,0); tcp.packet_hdr_bytes=_num(lines,210,8,1)
    tcp.max_packet_info=_num(lines,212); tcp.max_frame_info=_num(lines,213); tcp.cost=_num(lines,214)
    c.tech['TCPIP']=tcp
    c.allowed_cost=_num(lines,217,1000000)
    c.radio_sigma_db=_num(lines,220,3); c.radio_req_ci_db=_num(lines,221,6)
    # хвост подсети управления (LR8)
    for i,l in enumerate(lines):
        if 'Параметры ограничений подсети управления' in l:
            b=i+1; c.has_ctrl_section=True
            c.ctrl_weight_type=int(_num(lines,b,0)); c.ctrl_load_ml_kbps=_num(lines,b+1,100)
            c.ctrl_load_uu_kbps=_num(lines,b+2,100); c.ctrl_max_ou_per_group=_num(lines,b+3,30)
            c.ctrl_k_factor=_num(lines,b+4,-1); c.ctrl_max_retx=_num(lines,b+5,3)
            c.ctrl_max_time_ms=_num(lines,b+6,5); c.ctrl_p_bit_req=_num(lines,b+7,1e-5)
            c.ctrl_p_out_req=_num(lines,b+8,1e-3); break
    return c

def write_const(c, lines):
    L=list(lines)
    def req(r,start,n):
        _set_tok(L,start,0,r.msg_volume); _set_tok(L,start+1,0,r.intensity_per_hour)
        _set_tok(L,start+2,0,r.t_delivery_req)
        if n==7: _set_tok(L,start+3,0,r.t_delay_req_s); _set_tok(L,start+4,0,r.p_err_req)
        else: _set_tok(L,start+3,0,r.p_err_req)
        _set_tok(L,start+n-2,0,r.p_t_delivery_req)
        if n==7: _set_tok(L,start+n-1,0,r.p_t_delay_req)
    req(c.req['speech'],4,7); req(c.req['telecode'],12,5); req(c.req['data'],18,5); req(c.req['video'],24,7)
    _set_tok(L,32,0,c.p_no_link_req)
    for k,base in ((1,36),(2,42),(3,48)):
        m=c.media_ml[k]
        _set_tok(L,base,0,m.max_speed_mbps); _set_tok(L,base+1,0,m.p_bit_maxlen)
        _set_tok(L,base+2,0,m.norm_length_km); _set_tok(L,base+3,0,m.p_fail_per_km)
        _set_tok(L,base+4,0,m.cost_per_km_mbps); _set_tok(L,base+4,1,m.cost_kit)
    for k,base in zip(range(4,11),(56,62,68,74,80,86,92)):
        m=c.media_al[k]
        _set_tok(L,base,0,m.max_speed_mbps); _set_tok(L,base+1,0,m.p_bit_maxlen)
        _set_tok(L,base+2,0,m.norm_length_km); _set_tok(L,base+3,0,m.p_fail_kit); _set_tok(L,base+4,0,m.cost_kit)
    _set_tok(L,99,0,c.cable_atten_db_km); _set_tok(L,100,0,c.cable_cost_per_km)
    _set_tok(L,104,0,c.ta_speed_kbps); _set_tok(L,105,0,c.ta_max_compression_db)
    _set_tok(L,106,0,c.ta_cost); _set_tok(L,107,0,c.ta_cost_per_db)
    _set_tok(L,109,0,c.sa_cost); _set_tok(L,111,0,c.pc_cost)
    _set_tok(L,113,0,c.va_speed_kbps); _set_tok(L,114,0,c.va_max_compression_db)
    _set_tok(L,115,0,c.va_cost); _set_tok(L,116,0,c.va_cost_per_db)
    for i,v in zip([118,119,120,121,122,123,124,125,126,127],
                   [c.mt_max_power_w,c.mt_antenna_gain_db,c.mt_antenna_h_m,c.mt_noise_min,c.mt_max_speed_kbps,
                    c.mt_freq_min_mhz,c.mt_freq_max_mhz,c.mt_energy_gain_max_db,c.mt_cost_per_db,c.mt_cost_energy_potential]):
        _set_tok(L,i,0,v)
    for i,v in zip([129,130,131,132,133,134,135,136,137,138,139],
                   [c.bs_max_power_w,c.bs_antenna_gain_db,c.bs_mast_max_m,c.bs_noise_min,c.bs_max_speed_kbps,
                    c.bs_freq_min_mhz,c.bs_freq_max_mhz,c.bs_energy_gain_max_db,c.bs_cost_per_db,c.bs_cost_energy_potential,
                    c.bs_antenna_cost_per_m]):
        _set_tok(L,i,0,v)
    _set_tok(L,140,0,c.bs_max_transceivers); _set_tok(L,141,0,c.bs_p_fail_transceiver)
    _set_tok(L,142,0,c.bs_p_fail_antenna); _set_tok(L,143,0,c.bs_freq_band_cost)
    _set_tok(L,147,0,c.ckk_max_ports); _set_tok(L,148,0,c.ckk_max_speed_gbps); _set_tok(L,149,0,c.ckk_p_fail)
    _set_tok(L,150,0,c.ckk_cost_per_port); _set_tok(L,151,0,c.ckk_tech_cost)
    _set_tok(L,153,0,c.ckp_max_ports); _set_tok(L,154,0,c.ckp_max_speed_gbps); _set_tok(L,155,0,c.ckp_p_fail)
    _set_tok(L,156,0,c.ckp_cost_per_port); _set_tok(L,157,0,c.ckp_max_perf_mb_s); _set_tok(L,158,0,c.ckp_max_mem_kb)
    _set_tok(L,159,0,c.ckp_cost_per_perf); _set_tok(L,160,0,c.ckp_cost_per_mem_mb)
    def tech(t,base,fields):
        for attr,off,tok in fields: _set_tok(L,base+off,tok,getattr(t,attr))
    tech(c.tech['X25'],164,[('frame_hdr_bytes',0,0),('packet_hdr_bytes',1,0),('min_packet_info',2,0),('max_frame_info',3,0),('max_packet_info',4,0),('crc_bits',5,0),('cost',6,0)])
    tech(c.tech['FR'],172,[('frame_hdr_bytes',0,0),('min_frame_info',1,0),('max_frame_info',2,0),('crc_bits',3,0),('cost',4,0)])
    tech(c.tech['AAL1'],178,[('frame_hdr_bytes',0,0),('min_frame_info',1,0),('max_frame_info',2,0),('detect_info_bits',3,0),('detect_hdr_bits',4,0),('cost',5,0)])
    tech(c.tech['AAL2'],185,[('frame_hdr_bytes',0,0),('min_frame_info',1,0),('max_frame_info',2,0),('crc_bits',3,0),('detect_hdr_bits',4,0),('cost',5,0)])
    tech(c.tech['AAL34'],192,[('frame_hdr_bytes',0,0),('packet_hdr_bytes',1,0),('min_frame_info',2,0),('max_frame_info',3,0),('max_packet_info',4,0),('crc_bits',5,0),('detect_hdr_bits',6,0),('cost',7,0)])
    tech(c.tech['AAL5'],201,[('frame_hdr_bytes',0,0),('packet_hdr_bytes',1,0),('min_frame_info',2,0),('max_frame_info',3,0),('max_packet_info',4,0),('crc_bits',5,0),('detect_hdr_bits',6,0),('cost',7,0)])
    tcp=c.tech['TCPIP']
    _set_tok(L,210,0,tcp.frame_hdr_bytes); _set_tok(L,210,1,tcp.packet_hdr_bytes)
    _set_tok(L,212,0,tcp.max_packet_info); _set_tok(L,213,0,tcp.max_frame_info); _set_tok(L,214,0,tcp.cost)
    _set_tok(L,217,0,c.allowed_cost); _set_tok(L,220,0,c.radio_sigma_db); _set_tok(L,221,0,c.radio_req_ci_db)
    if c.has_ctrl_section:
        for i,l in enumerate(L):
            if 'Параметры ограничений подсети управления' in l:
                b=i+1
                for off,v in [(0,c.ctrl_weight_type),(1,c.ctrl_load_ml_kbps),(2,c.ctrl_load_uu_kbps),
                              (3,c.ctrl_max_ou_per_group),(4,c.ctrl_k_factor),(5,c.ctrl_max_retx),
                              (6,c.ctrl_max_time_ms),(7,c.ctrl_p_bit_req),(8,c.ctrl_p_out_req)]:
                    _set_tok(L,b+off,0,v)
                break
    return L

# ---------------------------------------------------------------- var_net.idn
AU_LINE0={'TA':3,'SA':16,'PC':29,'VA':42}
def _parse_line_block(lines, base, audio=False):
    p=LineParams()
    p.tech=int(_num(lines,base)); p.channel_speed_kbps=_num(lines,base+1)
    p.n_channels=int(_num(lines,base+2)); p.n_connecting=int(_num(lines,base+3))
    p.media=int(_num(lines,base+4)); p.used=int(_num(lines,base+5))
    p.x25_frame_info=_num(lines,base+6); p.fr_frame_info=_num(lines,base+7); p.x25_packet_info=_num(lines,base+8)
    p.atm34_packet_info=_num(lines,base+9); p.atm5_packet_info=_num(lines,base+10)
    p.perf_x25=_num(lines,base+11); p.perf_fr=_num(lines,base+12); p.perf_atm=_num(lines,base+13)
    o=14
    if audio:  # блоки АЛ/АЛ-БС содержат perf_au_* и mem_au_*
        p.perf_au_x25=_num(lines,base+14); p.perf_au_fr=_num(lines,base+15); p.perf_au_atm=_num(lines,base+16)
        p.mem_x25=_num(lines,base+17); p.mem_fr=_num(lines,base+18); p.mem_atm=_num(lines,base+19)
        p.mem_au_x25=_num(lines,base+20); p.mem_au_fr=_num(lines,base+21); p.mem_au_atm=_num(lines,base+22)
        p.tcp=int(_num(lines,base+23)); p.tcp_seg_len=_num(lines,base+24); p.ip_frag_len=_num(lines,base+25)
    else:
        p.mem_x25=_num(lines,base+14); p.mem_fr=_num(lines,base+15); p.mem_atm=_num(lines,base+16)
        p.tcp=int(_num(lines,base+17)); p.tcp_seg_len=_num(lines,base+18); p.ip_frag_len=_num(lines,base+19)
    return p

def _write_line_block(L, base, p, audio=False):
    vals=[p.tech,p.channel_speed_kbps,p.n_channels,p.n_connecting,p.media,p.used,
          p.x25_frame_info,p.fr_frame_info,p.x25_packet_info,p.atm34_packet_info,p.atm5_packet_info,
          p.perf_x25,p.perf_fr,p.perf_atm]
    if audio: vals+=[p.perf_au_x25,p.perf_au_fr,p.perf_au_atm,p.mem_x25,p.mem_fr,p.mem_atm,p.mem_au_x25,p.mem_au_fr,p.mem_au_atm,p.tcp,p.tcp_seg_len,p.ip_frag_len]
    else: vals+=[p.mem_x25,p.mem_fr,p.mem_atm,p.tcp,p.tcp_seg_len,p.ip_frag_len]
    for j,v in enumerate(vals): _set_tok(L,base+j,0,v)

def parse_var_net(lines):
    v=VarNet()
    for au,base in AU_LINE0.items():
        a=AuParams(); a.al_tech=int(_num(lines,base)); a.ml_tech=int(_num(lines,base+1))
        a.count_per_ap=int(_num(lines,base+2)); a.au_speed_kbps=_num(lines,base+3)
        a.al_number=int(_num(lines,base+4)); a.ml_group=int(_num(lines,base+5)); a.priority=int(_num(lines,base+6))
        a.tcp_al=int(_num(lines,base+7)); a.tcp_seg_len_al=_num(lines,base+8)
        a.tcp_ml=int(_num(lines,base+9)); a.tcp_seg_len_ml=_num(lines,base+10); a.ppp=int(_num(lines,base+11))
        v.au[au]=a
    for i,base in enumerate((56,83,110,137)): v.al[i+1]=_parse_line_block(lines,base,True)
    for i,base in enumerate((165,186,207,228)): v.ml[i+1]=_parse_line_block(lines,base,False)
    for i,base in enumerate((250,277)): v.bs_al[i+1]=_parse_line_block(lines,base,True)
    return v

def write_var_net(v, lines):
    L=list(lines)
    for au,base in AU_LINE0.items():
        a=v.au[au]
        vals=[a.al_tech,a.ml_tech,a.count_per_ap,a.au_speed_kbps,a.al_number,a.ml_group,a.priority,
              a.tcp_al,a.tcp_seg_len_al,a.tcp_ml,a.tcp_seg_len_ml,a.ppp]
        for j,x in enumerate(vals): _set_tok(L,base+j,0,x)
    for i,base in enumerate((56,83,110,137)): _write_line_block(L,base,v.al[i+1],True)
    for i,base in enumerate((165,186,207,228)): _write_line_block(L,base,v.ml[i+1],False)
    for i,base in enumerate((250,277)): _write_line_block(L,base,v.bs_al[i+1],True)
    return L

def parse_var_po(lines):
    p=VarPo(); g=lambda i,d=0.0:_num(lines,i,d)
    p.avg_freq_mhz=g(2,380); p.n_transceivers=int(g(3,4)); p.n_channels_per_carrier=int(g(4,1))
    p.speed_ta_kbps=g(5,64); p.speed_sa_kbps=g(6,64); p.tech_ta=int(g(7)); p.tech_sa=int(g(8))
    p.mt_antenna_h_m=g(9,1.5); p.mt_power_w=g(10,0.1); p.mt_noise=g(11,2); p.mt_energy_gain_db=g(12)
    p.bs_antenna_h_m=g(13,20); p.bs_power_w=g(14,10); p.bs_noise=g(15,2); p.bs_energy_gain_db=g(16)
    p.radio_speed_ta_kbps=g(17,64); p.radio_speed_sa_kbps=g(18,64)
    p.ml_group_ta=int(g(19,1)); p.ml_priority_ta=int(g(20,1)); p.ml_group_sa=int(g(21,2)); p.ml_priority_sa=int(g(22,1))
    p.tcp_ta=int(g(23)); p.tcp_sa=int(g(24)); p.ppp_ta=int(g(25)); p.ppp_sa=int(g(26))
    p.common_radio_channel=int(g(27)); p.controller_on_bs=int(g(28,1))
    p.include_mobile_subs=int(g(29,1)); p.include_fixed_subs=int(g(30)); p.signal_base=g(31,1)
    return p

def write_var_po(p, lines):
    L=list(lines)
    vals={2:p.avg_freq_mhz,3:p.n_transceivers,4:p.n_channels_per_carrier,5:p.speed_ta_kbps,6:p.speed_sa_kbps,
          7:p.tech_ta,8:p.tech_sa,9:p.mt_antenna_h_m,10:p.mt_power_w,11:p.mt_noise,12:p.mt_energy_gain_db,
          13:p.bs_antenna_h_m,14:p.bs_power_w,15:p.bs_noise,16:p.bs_energy_gain_db,17:p.radio_speed_ta_kbps,
          18:p.radio_speed_sa_kbps,19:p.ml_group_ta,20:p.ml_priority_ta,21:p.ml_group_sa,22:p.ml_priority_sa,
          23:p.tcp_ta,24:p.tcp_sa,25:p.ppp_ta,26:p.ppp_sa,27:p.common_radio_channel,28:p.controller_on_bs,
          29:p.include_mobile_subs,30:p.include_fixed_subs,31:p.signal_base}
    for i,v in vals.items(): _set_tok(L,i,0,v)
    return L

# ---------------------------------------------------------------- структура
def parse_ab(lines):
    a=AbData(); g=lambda i,d=0.0:_num(lines,i,d)
    a.n_groups=int(g(2,8)); a.n_ap_per_group=int(g(3,10)); a.n_subs_per_ap=int(g(4,10)); a.seed=int(g(5))
    a.group_diameter_px=g(6,80); a.min_dist_group_px=g(7,60); a.min_dist_ap_px=g(8,10)
    a.ap_coords=[]
    # Оригинал читает ВСЕ блоки групп, присутствующие в файле (в (ЛР-2_2) их 8
    # при заголовке n_groups=2, и rez суммирует АЛ по всем 8) — не ограничиваем заголовком.
    gi=0
    while 11+3*gi < len(lines):
        xs=_nums(lines[11+3*gi].split('X=')[0])
        ys=_nums(lines[12+3*gi].split('Y=')[0]) if 12+3*gi<len(lines) else []
        if not xs: break
        a.ap_coords.append([(int(xs[i]),int(ys[i])) for i in range(min(len(xs),len(ys)))])
        gi+=1
    a.ag_to_uk=[]
    for l in lines:
        if l.strip().startswith('Номер УК:'):
            a.ag_to_uk=[int(x) for x in re.findall(r'-?\d+',l)]
    return a

def write_ab(a):
    L=['Параметры структуры сети абонентского доступа',
       '---------------------------------------------',
       f'{a.n_groups:3d} - Количество абонентских групп (АГ) (1-30)',
       f'{a.n_ap_per_group:3d} - Количество абонентских пунктов (АГ) в АГ (1-100)',
       f'{a.n_subs_per_ap:3d} - Количество абонентов на одном АП (1-100)',
       f'{a.seed:6d} - Исх.знач.датчика случайной расстановки, 0-признак детерм.расст-ки по таблице коорд.',
       f'{int(a.group_diameter_px):3d} - Диаметр абонентской группы  (в пикселях)',
       f'{int(a.min_dist_group_px):3d} - Минимальное допустимое расстояние между АГ (в пикселях)',
       f'{int(a.min_dist_ap_px):3d} - Минимальное допустимое расстояние между АП (в пикселях)',
       'Дискретные координаты АП с шагом 100 м']
    for gi,grp in enumerate(a.ap_coords):
        L.append(f'Абонентская группа {gi+1:2d}')
        L.append(' '.join(f'{x:4d}' for x,y in grp)+' X=0-799, слева направо')
        L.append(' '.join(f'{y:4d}' for x,y in grp)+' Y=0-499, сверху вниз')
    L.append('')
    L.append('Узлы коммутации (УК), к которым подключаются АП каждой АГ')
    L.append('Номер АГ: '+ ' '.join(str(i+1) for i in range(len(a.ap_coords))))
    L.append('Номер УК: '+ ' '.join(str(v) for v in a.ag_to_uk))
    return L

def parse_uk(lines):
    u=UkData(); n=int(_num(lines,2,0))
    u.coords=[]
    for i in range(n):
        ns=_nums(lines[4+i].split('-')[0])
        if len(ns)>=2: u.coords.append((int(ns[0]),int(ns[1])))
    mstart=4+n+1
    u.adjacency=[]
    for i in range(n):
        row=[int(x) for x in re.findall(r'-?\d+',lines[mstart+i])][:n] if mstart+i<len(lines) else []
        row+= [0]*(n-len(row)); u.adjacency.append(row)
    u.uu_of_uk=[0]*n; u.group_of_uk=[0]*n
    for i,l in enumerate(lines):
        if 'Количество устройств управления' in l: u.n_control=int(_num(lines,i,0))
    # строки соответствия: три строки чисел после заголовка (УК / УУ / группа)
    for i,l in enumerate(lines):
        if l.strip().startswith('1') and i+2<len(lines) and i>0 and 'Соответствие' in lines[i-1]:
            r1=[int(x) for x in re.findall(r'-?\d+',lines[i])]
            r2=[int(x) for x in re.findall(r'-?\d+',lines[i+1])]
            r3=[int(x) for x in re.findall(r'-?\d+',lines[i+2])]
            for j,ukno in enumerate(r1):
                if 1<=ukno<=n and j<len(r2): u.uu_of_uk[ukno-1]=r2[j]
                if 1<=ukno<=n and j<len(r3): u.group_of_uk[ukno-1]=r3[j]
            break
    return u

def write_uk(u):
    n=len(u.coords)
    L=['Параметры структуры транспортной сети','-------------------------------------',
       f'{n:2d} - Количество узлов коммутации (УК) (1-30)',
       'Координаты УК (X=0-799, Y=0-499, Номер УК)']
    for i,(x,y) in enumerate(u.coords): L.append(f'{x:4d} {y:4d} - {i+1}')
    L.append('Матрица смежности УК (Sij=1/0 - есть/нет линии между УКi и УКj)')
    for row in u.adjacency: L.append(' '.join(str(int(v)) for v in row))
    L.append(f'{u.n_control} - Количество устройств управления (УУ НС) (1-30)')
    L.append('Соответствие номеров УК, расположенных на них УУ и закрепленных групп:')
    L.append('  '+' '.join(f'{i+1:2d}' for i in range(n)))
    L.append('  '+' '.join(f'{v:2d}' for v in u.uu_of_uk))
    L.append('  '+' '.join(f'{v:2d}' for v in u.group_of_uk))
    return L

def parse_bs(lines):
    b=BsData(); b.n_mobile_objects=int(_num(lines,2,200)); b.placement_mode=int(_num(lines,4,1))
    nbs=int(_num(lines,3,0)); b.stations=[]
    for i in range(nbs):
        if 6+i>=len(lines): break
        left,_,right=lines[6+i].partition('-')
        xs=[int(x) for x in re.findall(r'-?\d+',left)]; num=[int(x) for x in re.findall(r'-?\d+',right)]
        if len(xs)>=3: b.stations.append({'x':xs[0],'y':xs[1],'freq_group':xs[2],'number':num[0] if num else i+1})
    return b

def write_bs(b):
    L=['Параметры структуры сети подвижной радиосвязи','---------------------------------------------',
       f'{b.n_mobile_objects} - Количество подвижных объектов (ПО) (1-1000)',
       f'{len(b.stations):3d} - Количество базовых станций (0..30)',
       f'{b.placement_mode} - Способ задания координат БС (1 - по таблице, 0 - автоматически)',
       'Координаты БС (X=0-799, Y=0-499), Частотная группа и Номер БС']
    for s in b.stations:
        L.append(f"{s['x']:4d} {s['y']:4d}   {s['freq_group']}  -  {s['number']}")
    return L

# ---------------------------------------------------------------- каталог варианта
FILES=['const.idn','var_net.idn','var_po.idn','netsw_ab.idn','netsw_bs.idn','netsw_uk.idn']

def load_state_from_dir(path, name='Общие исходные данные'):
    st=EspState(name=name)
    st.const=parse_const(_lines(os.path.join(path,'const.idn')))
    st.raw_const_lines=_lines(os.path.join(path,'const.idn'))
    st.var_net=parse_var_net(_lines(os.path.join(path,'var_net.idn')))
    st.raw_varnet_lines=_lines(os.path.join(path,'var_net.idn'))
    st.var_po=parse_var_po(_lines(os.path.join(path,'var_po.idn')))
    st.ab=parse_ab(_lines(os.path.join(path,'netsw_ab.idn')))
    st.uk=parse_uk(_lines(os.path.join(path,'netsw_uk.idn')))
    st.bs=parse_bs(_lines(os.path.join(path,'netsw_bs.idn')))
    return st

def save_state_to_dir(st, path):
    os.makedirs(path, exist_ok=True)
    def dump(fn, lines):
        with open(os.path.join(path,fn),'w',encoding=ENC,newline='\r\n') as f: f.write('\r\n'.join(lines)+'\r\n')
    dump('const.idn', write_const(st.const, st.raw_const_lines))
    dump('var_net.idn', write_var_net(st.var_net, st.raw_varnet_lines))
    # var_po: шаблон из текущего каталога или минимальные строки
    vpo_path=os.path.join(path,'var_po.idn')
    base=_lines(vpo_path) if os.path.exists(vpo_path) else DEFAULT_VARPO_LINES
    dump('var_po.idn', write_var_po(st.var_po, base))
    dump('netsw_ab.idn', write_ab(st.ab))
    dump('netsw_bs.idn', write_bs(st.bs))
    dump('netsw_uk.idn', write_uk(st.uk))

DEFAULT_VARPO_LINES=[
'Варьируемые параметры элементов и технологий сети подвижной радиосвязи','----------------------------------------------------------------------',
'380 - Средняя частота (МГц)','4 - Количество несущих (приемопередатчиков БС)','1 - Количество каналов на несущей',
'64 - Скорость в канале ТА (кбит/с)','64 - Скорость в канале СА (кбит/с)','0 - Номер технологии в канале ТА (0-7)',
'0 - Номер технологии в канале СА (0-7)','1.5 - Высота антенны МТ (м)','0.10 - Мощность передатчика МТ (Вт)',
'2.0 - Коэффициент шума приемника МТ','0.0 - Энергетич.выигрыш от устройств повыш.достоверности (дБ)',
'20.0 - Высота антенны БС (м)','10.00 - Мощность передатчика БС (Вт)','2.0 - Коэффициент шума приемника БС',
'0.0 - Энергетич.выигрыш от устройств повыш.достоверности (дБ)','64.00 - Скорость в радиоканале от ТА (кбит/с)',
'64.00 - Скорость в радиоканале от СА (кбит/с)','1 - Номер выделенной группы каналов в магистральной линии для ТА',
'1 - Номер приоритета в МЛ для ТА','2 - Номер выделенной группы каналов в магистральной линии для СА',
'1 - Номер приоритета в МЛ для СА','0 - Признак использования TCP/IP в ТА (1/0)','0 - Признак использования TCP/IP в СА (1/0)',
'0 - Признак использования PPP в PЛ от МТА (1/0)','0 - Признак использования PPP в PЛ от МСА (1/0)',
'0 - Признак совмещения радиоканала (1/0)','1 - Признак расположения контролера на БС (1/0)',
'1 - Признак включения в СПР ПО (1/0)','0 - Признак включения в СПР АП (1/0)','1.00 - База сигналов (раз)']
