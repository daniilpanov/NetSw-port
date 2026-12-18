"""Вспомогательные функции оригинала, восстановленные по дизасму (0x4C30B4..0x4C3528).
Все константы — точные Extended-константы из бинаря (0.641, 0.443, 0.75, 1e-7)."""
import math

def q_approx(x):
    """0x4C3188: Q(x) ≈ 0.641*exp(-0.443*(|x|+0.75)^2) с зеркалированием для x<=0.
    При x>0: 0.641*exp(-0.443*(x+0.75)^2); при x<=0: 1 - то же при |x|."""
    q = 0.641*math.exp(-0.443*(abs(x)+0.75)**2)
    return q if x>0 else 1.0-q

def pow_ab(a, b):
    """0x4C312C: b^a; a==0 -> 1.0; b<=0 -> 0.0 (при a!=0)."""
    if a==0.0: return 1.0
    if b<=0.0: return 0.0
    return math.exp(a*math.log(b))

def binom_coeff(k, n):
    """0x4C30B4: C(k,n) = prod_{i=1..n} (k-n+i)/i; защиты оригинала: n<=0 или k<=n или k<=1 -> 1.0."""
    if n<=0 or k<=n or k<=1: return 1.0
    r=1.0
    for i in range(1,n+1): r*= (k-n+i)/i
    return r

def poisson_term(k, a):
    """0x4C32C8: a^k/k! (k<=0 -> 1.0)."""
    if k<=0: return 1.0
    r=1.0
    for i in range(1,k+1): r=r*a/i
    return r

def erlang_c_wait_prob(c, a):
    """0x4C3314 при t=0: вероятность ожидания Pw = [A^c/c! * c/(c-a)] / [sum_{k<c} A^k/k! + A^c/c! * c/(c-a)].
    Защиты: c<=a или c==0 -> 1.0."""
    if c<=a or c==0: return 1.0
    s=sum(poisson_term(k,a) for k in range(c))
    t=poisson_term(c,a)*c/(c-a)
    return t/(s+t)

def erlang_wait_exceed(c, t, t_serv, a):
    """0x4C3314 полностью: P(Wq>t) = Pw * exp(-(c-a)*t/t_serv); защиты: t<0 -> 1.0."""
    if t<0: return 1.0
    if c<=a or c==0: return 1.0
    return erlang_c_wait_prob(c,a)*math.exp(-(c-a)*t/t_serv)

def geom_helper(n, p):
    """0x4C3408: (1-p)*p^(n+1)/(1-p^(n+2)); при |p-1|<1e-7 (и n>=0) -> 1/(n+2); n<0 -> 1.0."""
    if n<0: return 1.0
    if abs(p-1.0)<1e-7: return 1.0/(n+2)
    t=pow_ab(n+1,p)
    return (1.0-p)*t/(1.0-p*t)

def binom_tail_ge2(n, p):
    """0x4C34AC: 1-(1-p)^n - n*p*(1-p)^(n-1)  (P(X>=2), X~Bin(n,p))."""
    return 1.0-pow_ab(n,1.0-p)-n*p*pow_ab(n-1,1.0-p)

def q_inv(p):
    """Обратная к q_approx (из 0x4C3528): S = sqrt(ln(0.641/p)/0.443) - 0.75."""
    if p<=0: return 0.0
    return math.sqrt(max(math.log(0.641/p)/0.443,0.0))-0.75

def pb_xdsl(p_bit_maxlen, norm_length_km, max_speed_kbps, length_km, speed_kbps, atten_db_km):
    """0x4C3528 (восстановлено): Pb(xDSL) = Q( S0 * (Vmax/V) * 10^(0.1*atten*(Lнорм-L)) ),
    где S0 = Q^-1(p_bit_maxlen). При L=Lнорм и V=Vmax даёт точно p_bit_maxlen."""
    if speed_kbps<=0 or max_speed_kbps<=0: return float(p_bit_maxlen)
    s0=q_inv(p_bit_maxlen)
    t=pow_ab(0.1*atten_db_km*(norm_length_km-length_km), 10.0)
    return q_approx(s0*(max_speed_kbps/speed_kbps)*t)
