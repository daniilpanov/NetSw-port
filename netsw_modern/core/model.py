"""Модель состояния NetSw: структуры САД/ТС/СПР, const/var параметры, подсеть управления.
Координаты хранятся в пикселях карты 800x500 (1 px = 100 м = 0.1 км), как в netsw_*.idn.
"""
from dataclasses import dataclass, field, replace
import copy

PX_KM = 0.1
MAP_W, MAP_H = 800, 500
MAX_UK = 30
MAX_BS = 30

# Технологии (const.idn, секция «Номера сетевых технологий»)
TECH_NAMES = {0:'ФЗК',1:'КК',2:'X.25',3:'FR',4:'ATM/AAL1',5:'ATM/AAL2',6:'ATM/AAL34',7:'ATM/AAL5'}
TECH_UI = ['ФЗК','КК','X.25','FR','ATM']  # варианты комбо в Form3 (ATM -> AAL подменю)
AAL_OF_TECH = {4:1,5:2,6:3,7:5}
TECH_OF_AAL = {1:4,2:5,3:6,5:7}
# Типы линий связи (const.idn)
MEDIA_NAMES = {1:'РРЛ',2:'КЛС',3:'ВОЛС',4:'V.34',5:'DSL',6:'IDSL',7:'HDSL',8:'SDSL',9:'ADSL',10:'VDSL'}
AU_TYPES = ['TA','SA','PC','VA']            # ТА, СА, ПК, ВА
AU_RU = {'TA':'ТА','SA':'СА','PC':'ПК','VA':'ВА'}
ROUTES = [('TA','TA','ТА-ТА'),('SA','SA','СА-СА'),('PC','PC','ПК-ПК'),
          ('VA','VA','ВА-ВА'),('MTA','TA','МТ-ТА'),('MSA','SA','МТ-СА')]
ROUTE_SERVICE = {'TA':'speech','SA':'telecode','PC':'data','VA':'video','MTA':'speech','MSA':'telecode'}

CAP_S = 999999.0  # потолок времени стадии в оригинале при rho>=1 (наблюдается в netsw.rez)

@dataclass
class Requirement:
    msg_volume: float = 0.0        # мин (речь/видео) или кбайт (телекод/файлы)
    intensity_per_hour: float = 0.0
    t_delivery_req: float = 0.0    # мин или сек (см. поле latency_unit)
    is_minutes: bool = True
    t_delay_req_s: float = 0.0     # сек, 0 = не нормируется
    p_err_req: float = 0.0         # на бит (речь/видео) или на сообщение
    p_t_delivery_req: float = 0.0
    p_t_delay_req: float = 0.0

@dataclass
class MediaML:  # магистральные среды 1..3
    name: str=''; max_speed_mbps: float=0.0; p_bit_maxlen: float=0.0
    norm_length_km: float=0.0; p_fail_per_km: float=0.0
    cost_per_km_mbps: float=0.0; cost_kit: float=0.0

@dataclass
class MediaAL:  # абонентские среды 4..10
    name: str=''; max_speed_mbps: float=0.0; p_bit_maxlen: float=0.0
    norm_length_km: float=0.0; p_fail_kit: float=0.0; cost_kit: float=0.0

@dataclass
class TechConst:  # параметры технологий пакетной передачи (const.idn)
    frame_hdr_bytes: float=0.0; packet_hdr_bytes: float=0.0
    min_frame_info: float=0.0; max_frame_info: float=0.0
    min_packet_info: float=0.0; max_packet_info: float=0.0
    crc_bits: float=0.0; detect_hdr_bits: float=0.0; cost: float=0.0
    detect_info_bits: float=0.0

@dataclass
class ConstData:
    req: dict = field(default_factory=dict)          # speech/telecode/data/video -> Requirement
    p_no_link_req: float = 0.01
    media_ml: dict = field(default_factory=dict)     # 1..3
    media_al: dict = field(default_factory=dict)     # 4..10
    cable_atten_db_km: float = 1.0; cable_cost_per_km: float = 10.0
    ta_speed_kbps: float = 64.0; ta_max_compression_db: float = 18.0
    ta_cost: float = 50.0; ta_cost_per_db: float = 10.0
    sa_cost: float = 30.0; pc_cost: float = 500.0
    va_speed_kbps: float = 144000.0; va_max_compression_db: float = 40.0
    va_cost: float = 1000.0; va_cost_per_db: float = 20.0
    mt_max_power_w: float = 5.0; mt_antenna_gain_db: float = 0.0; mt_antenna_h_m: float = 1.5
    mt_noise_min: float = 0.5; mt_max_speed_kbps: float = 1500.0
    mt_freq_min_mhz: float = 100.0; mt_freq_max_mhz: float = 2000.0
    mt_energy_gain_max_db: float = 10.0; mt_cost_per_db: float = 20.0; mt_cost_energy_potential: float = 1e-14
    bs_max_power_w: float = 100.0; bs_antenna_gain_db: float = 6.0; bs_mast_max_m: float = 50.0
    bs_noise_min: float = 0.5; bs_max_speed_kbps: float = 1500.0
    bs_freq_min_mhz: float = 100.0; bs_freq_max_mhz: float = 2000.0
    bs_energy_gain_max_db: float = 13.0; bs_cost_per_db: float = 20.0; bs_cost_energy_potential: float = 1e-14
    bs_antenna_cost_per_m: float = 500.0; bs_max_transceivers: int = 20
    bs_p_fail_transceiver: float = 0.0005; bs_p_fail_antenna: float = 0.0001
    bs_freq_band_cost: float = 10.0
    ckk_max_ports: float = 10000.0; ckk_max_speed_gbps: float = 100.0; ckk_p_fail: float = 0.0
    ckk_cost_per_port: float = 50.0; ckk_tech_cost: float = 100.0
    ckp_max_ports: float = 10000.0; ckp_max_speed_gbps: float = 100.0; ckp_p_fail: float = 0.0
    ckp_cost_per_port: float = 10.0; ckp_max_perf_mb_s: float = 60000.0; ckp_max_mem_kb: float = 512000.0
    ckp_cost_per_perf: float = 10.0; ckp_cost_per_mem_mb: float = 10.0
    tech: dict = field(default_factory=dict)         # 'X25','FR','AAL1','AAL2','AAL34','AAL5','TCPIP'
    allowed_cost: float = 1000000.0
    radio_sigma_db: float = 3.0; radio_req_ci_db: float = 6.0
    # --- подсеть управления (только LR8 const.idn, хвост файла) ---
    ctrl_weight_type: int = 0; ctrl_load_ml_kbps: float = 100.0; ctrl_load_uu_kbps: float = 100.0
    ctrl_max_ou_per_group: float = 30.0; ctrl_k_factor: float = -1.0
    ctrl_max_retx: float = 3.0; ctrl_max_time_ms: float = 5.0
    ctrl_p_bit_req: float = 1e-5; ctrl_p_out_req: float = 1e-3
    has_ctrl_section: bool = False

@dataclass
class AuParams:  # тракт передачи по типу АУ (var_net.idn, верх)
    al_tech: int=0; ml_tech: int=1; count_per_ap: int=1; au_speed_kbps: float=64.0
    al_number: int=1; ml_group: int=1; priority: int=1
    tcp_al: int=0; tcp_seg_len_al: float=1024.0; tcp_ml: int=0; tcp_seg_len_ml: float=1024.0; ppp: int=0

@dataclass
class LineParams:  # блок АЛ / МЛ / АЛ-БС (var_net.idn)
    tech: int=0; channel_speed_kbps: float=64.0; n_channels: int=1; n_connecting: int=1
    media: int=2; used: int=1
    x25_frame_info: float=132.0; fr_frame_info: float=128.0; x25_packet_info: float=128.0
    atm34_packet_info: float=65535.0; atm5_packet_info: float=65535.0
    perf_x25: float=1.0; perf_fr: float=1.0; perf_atm: float=1.0
    perf_au_x25: float=1.0; perf_au_fr: float=1.0; perf_au_atm: float=1.0
    mem_x25: float=1.0; mem_fr: float=1.0; mem_atm: float=1.0
    mem_au_x25: float=1.0; mem_au_fr: float=1.0; mem_au_atm: float=1.0
    tcp: int=0; tcp_seg_len: float=0.0; ip_frag_len: float=0.0

@dataclass
class VarNet:
    au: dict = field(default_factory=dict)        # TA/SA/PC/VA -> AuParams
    al: dict = field(default_factory=lambda:{i:LineParams() for i in range(1,5)})
    ml: dict = field(default_factory=lambda:{i:LineParams() for i in range(1,5)})
    bs_al: dict = field(default_factory=lambda:{i:LineParams() for i in range(1,3)})

@dataclass
class VarPo:  # var_po.idn — параметры СПР
    avg_freq_mhz: float=380.0; n_transceivers: int=4; n_channels_per_carrier: int=1
    speed_ta_kbps: float=64.0; speed_sa_kbps: float=64.0; tech_ta: int=0; tech_sa: int=0
    mt_antenna_h_m: float=1.5; mt_power_w: float=0.1; mt_noise: float=2.0; mt_energy_gain_db: float=0.0
    bs_antenna_h_m: float=20.0; bs_power_w: float=10.0; bs_noise: float=2.0; bs_energy_gain_db: float=0.0
    radio_speed_ta_kbps: float=64.0; radio_speed_sa_kbps: float=64.0
    ml_group_ta: int=1; ml_priority_ta: int=1; ml_group_sa: int=2; ml_priority_sa: int=1
    tcp_ta: int=0; tcp_sa: int=0; ppp_ta: int=0; ppp_sa: int=0; common_radio_channel: int=0
    controller_on_bs: int=1; include_mobile_subs: int=1; include_fixed_subs: int=0
    signal_base: float=1.0

@dataclass
class AbData:  # netsw_ab.idn
    n_groups: int=8; n_ap_per_group: int=10; n_subs_per_ap: int=10; seed: int=11101
    group_diameter_px: float=80; min_dist_group_px: float=60; min_dist_ap_px: float=10
    ap_coords: list = field(default_factory=list)   # [группа][АП] = (x,y) px
    ag_to_uk: list = field(default_factory=list)    # номер УК (1-based) на группу

@dataclass
class UkData:  # netsw_uk.idn
    coords: list = field(default_factory=list)      # [(x,y)...] только активные УК
    adjacency: list = field(default_factory=list)   # NxN 0/1
    # подсеть управления (LR8): строки 17-21 netsw_uk.idn
    n_control: int=0
    uu_of_uk: list = field(default_factory=list)    # 0=нет УУ, иначе номер УУ (ЦУУ=1 на УК-1)
    group_of_uk: list = field(default_factory=list) # номер УУ, которому закреплён ОУ этого УК (0=не задан)

@dataclass
class BsData:  # netsw_bs.idn
    n_mobile_objects: int=200
    stations: list = field(default_factory=list)   # [{x,y,freq_group,number}]
    placement_mode: int=1                           # 1=по таблице, 0=автоматически

@dataclass
class EspState:
    """Полное состояние (ядро). variant_mode: 'main' | 'LR6' | 'LR8' | 'union'."""
    name: str = 'Общие исходные данные'
    ab: AbData = field(default_factory=AbData)
    uk: UkData = field(default_factory=UkData)
    bs: BsData = field(default_factory=BsData)
    const: ConstData = field(default_factory=ConstData)
    var_net: VarNet = field(default_factory=VarNet)
    var_po: VarPo = field(default_factory=VarPo)
    variant_mode: str = 'union'
    show_structure_panel: bool = False
    show_subscriber_lines: bool = False
    show_bs_zones: bool = False
    show_grid: bool = False
    control_mode: bool = False
    control_auto_form_groups: bool = False
    requested_connectivity: int = 0
    synth_step: int = 0
    synth_max_steps: int = 0
    raw_const_lines: list = field(default_factory=list)
    raw_varnet_lines: list = field(default_factory=list)

    @property
    def graphs_enabled(self): return self.variant_mode in ('LR6','union')
    @property
    def control_enabled(self): return self.variant_mode in ('LR8','union')

    def clone(self): return copy.deepcopy(self)
