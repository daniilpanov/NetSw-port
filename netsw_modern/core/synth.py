"""Автосинтез: расстановка АП по варианту (seed), размещение УК, синтез МЛ по
связности (добавление рёбер по возрастанию длины), равномерное размещение БС."""
import math, itertools
from .model import PX_KM, MAP_W, MAP_H
from .calc import dist_km, connectivity_matrix, adjacency_list

class DelphiRandom:
    """Детерминированный ГСЧ (линейный конгруэнтный, как Delphi Random*):
    seed = seed*134775813 + 1; выдача — старшие биты. Точная повторная расстановка
    АП оригинала не воспроизводится (алгоритм размещения закрыт) — генерирует
    детерминированную расстановку по документированым ограничениям."""
    def __init__(self, seed): self.s=int(seed)&0xFFFFFFFF or 1
    def next(self):
        self.s=(self.s*134775813+1)&0xFFFFFFFF
        return self.s
    def randrange(self,n):
        if n<=1: return 0
        self.next()
        return (self.s>>16)%n
    def uniform(self,a,b):
        self.next(); return a+(b-a)*((self.s>>8)/16777216.0)

def generate_ap(seed, n_groups=8, n_ap=10, diameter=80, min_group=60, min_ap=10):
    rng=DelphiRandom(seed); groups=[]; centers=[]
    tries=0
    while len(centers)<n_groups and tries<10000:
        tries+=1
        cx=rng.randrange(MAP_W); cy=rng.randrange(MAP_H)
        if all(math.hypot(cx-x,cy-y)>=min_group for x,y in centers):
            centers.append((cx,cy)); aps=[]; atries=0
            while len(aps)<n_ap and atries<1000:
                atries+=1
                x=int(min(max(cx+rng.uniform(-diameter/2,diameter/2),0),MAP_W-1))
                y=int(min(max(cy+rng.uniform(-diameter/2,diameter/2),0),MAP_H-1))
                if all(math.hypot(x-x2,y-y2)>=min_ap for x2,y2 in aps): aps.append((x,y))
            while len(aps)<n_ap: aps.append((cx,cy))
            groups.append(aps)
    return groups

def optimal_uk_point(points_px, criterion='min_sum'):
    """Оптимальная точка УК для группы АП: min_sum — геометрическая медиана (Weiszfeld),
    min_max — центр минимальной охватывающей окружности (приближение Велця + локальный поиск)."""
    pts=[(float(x),float(y)) for x,y in points_px]
    if not pts: return (0,0)
    if criterion=='min_sum':
        x=sum(p[0] for p in pts)/len(pts); y=sum(p[1] for p in pts)/len(pts)
        for _ in range(200):
            numx=numy=den=0.0
            for px,py in pts:
                d=max(math.hypot(x-px,y-py),1e-9); w=1/d; numx+=px*w; numy+=py*w; den+=w
            nx,ny=numx/den,numy/den
            if math.hypot(nx-x,ny-y)<1e-6: x,y=nx,ny; break
            x,y=nx,ny
        return (int(round(x)),int(round(y)))
    # min_max: перебор по сетке центров тяжести пар + локальный спуск
    best=None
    for p in pts:
        for q in pts:
            cx,cy=(p[0]+q[0])/2,(p[1]+q[1])/2
            r=max(math.hypot(cx-px,cy-py) for px,py in pts)
            if best is None or r<best[0]: best=(r,cx,cy)
    r,x,y=best; step=8.0
    while step>=0.5:
        improved=False
        for dx,dy in ((step,0),(-step,0),(0,step),(0,-step),(step,step),(step,-step),(-step,step),(-step,-step)):
            nr=max(math.hypot(x+dx-px,y+dy-py) for px,py in pts)
            if nr<r: r,x,y=nr,x+dx,y+dy; improved=True
        if not improved: step/=2
    return (int(round(x)),int(round(y)))

def synth_ml_edges(coords_px, connectivity):
    """Рёбра по возрастанию длины до достижения минимальной связности K (алгоритм оригинала:
    последовательная минимизация самой длинной МЛ). Возвращает (edges, steps)
    где steps — число перебранных вариантов-кандидатов (длина списка всех рёбер)."""
    n=len(coords_px)
    if n<2: return [],0
    pairs=sorted(((dist_km(coords_px[i],coords_px[j]),i,j) for i in range(n) for j in range(i+1,n)))
    adj=[[] for _ in range(n)]; edges=[]
    def minconn():
        if n<2: return 0
        M=connectivity_matrix(adj)
        return min(M[i][j] for i in range(n) for j in range(n) if i!=j)
    for L,i,j in pairs:
        if connectivity>0 and minconn()>=connectivity: break
        adj[i].append(j); adj[j].append(i); edges.append((i,j))
        if connectivity<=0:
            # K=0: только связность графа (остов = MST по Крускалу на этом же порядке)
            if minconn()>=1: break
    # при K=0 результат выше — дерево; убедиться
    return [(i+1,j+1) for i,j in edges], len(pairs)

def place_bs_uniform(n_bs, domain=(0,0,MAP_W,MAP_H), pool=None):
    """Равномерное размещение БС: farthest-point sampling + итерации Ллойда по сетке."""
    if n_bs<=0: return []
    x0,y0,x1,y1=domain
    grid=[(x,y) for x in range(x0,x1+1,20) for y in range(y0,y1+1,20)]
    centers=[grid[len(grid)//2]]
    while len(centers)<n_bs:
        best=None
        for p in grid:
            d=min(math.hypot(p[0]-c[0],p[1]-c[1]) for c in centers)
            if best is None or d>best[0]: best=(d,p)
        centers.append(best[1])
    for _ in range(30):
        sums=[[0.0,0.0,0] for _ in centers]
        for p in grid:
            k=min(range(len(centers)),key=lambda i:math.hypot(p[0]-centers[i][0],p[1]-centers[i][1]))
            sums[k][0]+=p[0]; sums[k][1]+=p[1]; sums[k][2]+=1
        new=[(int(s[0]/s[2]),int(s[1]/s[2])) if s[2] else centers[i] for i,s in enumerate(sums)]
        if new==centers: break
        centers=new
    return centers
