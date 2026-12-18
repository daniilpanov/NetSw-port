"""NetSw modern — ядро (без GUI): модель, .idn IO, расчёты по ЛР-1..ЛР-8."""
from .model import *
from .state import default_state, full_state, load_variant, save_variant
__all__=['default_state','full_state','load_variant','save_variant']
