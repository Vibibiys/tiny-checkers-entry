# Tiny checkers engine (MIT, see LICENSE): bitboard negamax with a
# transposition table, killers, history, capture extensions and iterative
# deepening under a fixed node budget (never a clock, so replays match).
# Plays through the env at MAKEFUN_ENV_URL: POST /game serves the game in
# play, POST /move plays a move, exit when the env answers status "done".
import json
import os
import random
import sys
from http.client import HTTPConnection
from urllib.parse import urlparse

ST = [-1] * 128
JP = [-1] * 128
for s in range(32):
    r, f = s >> 2, ((s & 3) << 1) | ((s >> 2) & 1)
    for d, (dr, df) in enumerate(((1, -1), (1, 1), (-1, -1), (-1, 1))):
        r1, f1 = r + dr, f + df
        if 0 <= r1 < 8 and 0 <= f1 < 8:
            ST[s * 4 + d] = r1 * 4 + (f1 >> 1)
        r2, f2 = r1 + dr, f1 + df
        if 0 <= r2 < 8 and 0 <= f2 < 8:
            JP[s * 4 + d] = r2 * 4 + (f2 >> 1)

_r = random.Random(1123581321)
ZK = [_r.getrandbits(64) for _ in range(4 * 32 + 1)]
QK = [_r.getrandbits(64) for _ in range(41)]

ADV = [0, 2, 4, 7, 11, 16, 22, 0]
MP = []
KP = []
for s in range(32):
    r, f = s >> 2, ((s & 3) << 1) | ((s >> 2) & 1)
    v = ADV[r]
    if 2 <= r <= 5 and 2 <= f <= 5:
        v += 4
    if f == 0 or f == 7:
        v -= 2
    if r == 0:
        v += 9 if f in (2, 6) else 5 if f == 4 else 0
    MP.append(v)
    KP.append(4 * min(f, 7 - f) + 2 * min(r, 7 - r) - 8)

SMB = []
SMW = []
SMK = []
for s in range(32):
    mb = mw = 0
    for d in range(4):
        t = ST[s * 4 + d]
        if t >= 0:
            if d < 2:
                mb |= 1 << t
            else:
                mw |= 1 << t
    SMB.append(mb)
    SMW.append(mw)
    SMK.append(mb | mw)

KINGV = 175
MOBW = 3
PV = [[100 + MP[s] for s in range(32)], [KINGV + KP[s] for s in range(32)],
      [-(100 + MP[31 - s]) for s in range(32)], [-(KINGV + KP[31 - s]) for s in range(32)]]
MVV = [100, KINGV, -100, -KINGV]
MATE = 100000
B = W = K = 0
SIDE = 0
QUIET = 0
GPLY = 0
HASH = 0
SCO = 0
MAT = 0
PCNT = 0
NODES = 0
BUDGET = 0
ABORT = False
UNDO = []
TT = [None] * (1 << 18)
KILL = [[0, 0, 0, 0] for _ in range(130)]
HIST = [0] * 2048


def gen(us, them, kings, side):
    occ = us | them
    crown = 0xF0000000 if side == 0 else 15
    mf = 0 if side == 0 else 2
    mv = []
    cp = []
    pcs = us
    while pcs:
        l = pcs & -pcs
        s = l.bit_length() - 1
        pcs ^= l
        king = (kings >> s) & 1
        _jmp(s, s, king, 0 if king else mf, 3 if king else mf + 1,
             occ & ~l, them, 0, crown, mv, cp)
    if mv:
        return mv, cp
    pcs = us
    while pcs:
        l = pcs & -pcs
        s = l.bit_length() - 1
        pcs ^= l
        king = (kings >> s) & 1
        for d in range(0 if king else mf, (3 if king else mf + 1) + 1):
            t = ST[s * 4 + d]
            if t >= 0 and not (occ >> t) & 1:
                mv.append(s | t << 5 | ((1 << 10) if not king and (crown >> t) & 1 else 0))
                cp.append(0)
    return mv, cp


def _jmp(start, s, king, first, last, occ, them, taken, crown, mv, cp):
    any_j = False
    for d in range(first, last + 1):
        land = JP[s * 4 + d]
        if land < 0 or (occ >> land) & 1:
            continue
        mid = ST[s * 4 + d]
        if not (them >> mid) & 1:
            continue
        any_j = True
        t = taken | (1 << mid)
        if not king and (crown >> land) & 1:
            _add(start | land << 5 | (1 << 10), t, mv, cp)
        else:
            _jmp(start, land, king, first, last, occ & ~(1 << mid),
                 them & ~(1 << mid), t, crown, mv, cp)
    if not any_j and taken:
        _add(start | s << 5, taken, mv, cp)


def _add(m, taken, mv, cp):
    i = len(mv) - 1
    while i >= 0:
        if (mv[i] & 31) != (m & 31):
            break
        if mv[i] == m and cp[i] == taken:
            return
        i -= 1
    mv.append(m)
    cp.append(taken)


def draw_score():
    if MAT > 150:
        return -20 if SIDE == 0 else 20
    if MAT < -150:
        return 20 if SIDE == 0 else -20
    return 0


def ev():
    mob = 0
    occ = B | W
    m = B
    while m:
        l = m & -m
        s = l.bit_length() - 1
        m ^= l
        mob += ((SMK[s] if (K >> s) & 1 else SMB[s]) & ~occ).bit_count()
    m = W
    while m:
        l = m & -m
        s = l.bit_length() - 1
        m ^= l
        mob -= ((SMK[s] if (K >> s) & 1 else SMW[s]) & ~occ).bit_count()
    t = MAT * (24 - PCNT)
    sc = SCO + (t // 96 if t >= 0 else -((-t) // 96)) + MOBW * mob
    return sc if SIDE == 0 else -sc


def make(m, c):
    global B, W, K, SIDE, QUIET, GPLY, HASH, SCO, MAT, PCNT
    UNDO.append((B, W, K, QUIET, HASH, SCO, MAT, PCNT))
    frm = m & 31
    to = (m >> 5) & 31
    us = SIDE
    wk = (K >> frm) & 1
    nk = wk or ((m >> 10) & 1)
    SCO += PV[us * 2 + nk][to] - PV[us * 2 + wk][frm]
    MAT += MVV[us * 2 + nk] - MVV[us * 2 + wk]
    t = c
    while t:
        l = t & -t
        s = l.bit_length() - 1
        t ^= l
        ci = (us ^ 1) * 2 + ((K >> s) & 1)
        HASH ^= ZK[ci * 32 + s]
        SCO -= PV[ci][s]
        MAT -= MVV[ci]
    PCNT -= c.bit_count()
    HASH ^= ZK[(us * 2 + wk) * 32 + frm]
    HASH ^= ZK[(us * 2 + nk) * 32 + to]
    if us == 0:
        B = (B ^ (1 << frm)) | (1 << to)
        W &= ~c
    else:
        W = (W ^ (1 << frm)) | (1 << to)
        B &= ~c
    K &= ~c
    if wk:
        K ^= (1 << frm) | (1 << to)
    elif nk:
        K |= 1 << to
    QUIET = 0 if c else QUIET + 1
    SIDE ^= 1
    HASH ^= ZK[128]
    GPLY += 1


def unmake():
    global B, W, K, SIDE, QUIET, GPLY, HASH, SCO, MAT, PCNT
    B, W, K, QUIET, HASH, SCO, MAT, PCNT = UNDO.pop()
    SIDE ^= 1
    GPLY -= 1


def neg(depth, alpha, beta, ply):
    global NODES, ABORT
    NODES += 1
    if NODES >= BUDGET:
        ABORT = True
        return 0
    if QUIET >= 40:
        return draw_score()
    us = B if SIDE == 0 else W
    them = W if SIDE == 0 else B
    mv, cp = gen(us, them, K, SIDE)
    if not mv:
        return -MATE + ply
    if GPLY >= 400:
        return draw_score()
    cap = cp[0] != 0
    if ply >= 128 or (depth <= 0 and not cap):
        return ev()
    if depth < 0:
        depth = 0
    key = HASH ^ QK[QUIET]
    slot = key & 262143
    ent = TT[slot]
    ttm, ttc = -1, 0
    if ent is not None and ent[0] == key:
        ttm, ttc = ent[4], ent[5]
        if ent[1] >= depth:
            s = ent[3]
            if s > MATE - 128:
                s -= ply
            elif s < -MATE + 128:
                s += ply
            if ent[2] == 0 or (ent[2] == 1 and s >= beta) or (ent[2] == 2 and s <= alpha):
                return s
    order = []
    k1 = KILL[ply]
    for i in range(len(mv)):
        m, c = mv[i], cp[i]
        if m == ttm and c == ttc:
            s = 6000000
        elif c:
            s = 5000000 + (c.bit_count() * 4 + (c & K).bit_count()) * 2 + ((m >> 10) & 1)
        elif (m >> 10) & 1:
            s = 4000000
        elif m == k1[0] and c == k1[1]:
            s = 3000001
        elif m == k1[2] and c == k1[3]:
            s = 3000000
        else:
            s = min(HIST[SIDE * 1024 + (m & 1023)], 2999999)
        order.append((-s, i, m, c))
    order.sort()
    alpha0 = alpha
    best = -MATE - 1
    bm, bc = mv[0], cp[0]
    cd = depth - 1 if len(mv) > 1 else depth
    first = True
    for _, _, m, c in order:
        make(m, c)
        if first:
            s = -neg(cd, -beta, -alpha, ply + 1)
            first = False
        else:
            s = -neg(cd, -alpha - 1, -alpha, ply + 1)
            if not ABORT and alpha < s < beta:
                s = -neg(cd, -beta, -alpha, ply + 1)
        unmake()
        if ABORT:
            return 0
        if s > best:
            best, bm, bc = s, m, c
        if s > alpha:
            alpha = s
        if alpha >= beta:
            if c == 0 and not (m >> 10) & 1:
                if not (k1[0] == m and k1[1] == 0):
                    k1[2], k1[3] = k1[0], k1[1]
                    k1[0], k1[1] = m, 0
                h = SIDE * 1024 + (m & 1023)
                HIST[h] += depth * depth + 1
            break
    s = best
    if s > MATE - 128:
        s += ply
    elif s < -MATE + 128:
        s -= ply
    old = TT[slot]
    if old is None or old[0] != key or depth >= old[1]:
        TT[slot] = (key, depth, 0 if best > alpha0 and best < beta else 1 if best >= beta else 2, s, bm, bc)
    return best


def path_of(frm, to, caps):
    if caps == 0:
        return [frm, to]
    us = B if SIDE == 0 else W
    them = W if SIDE == 0 else B
    king = (K >> frm) & 1
    occ = (B | W) & ~(1 << frm)
    crown = 0xF0000000 if SIDE == 0 else 15
    mf = 0 if SIDE == 0 else 2
    path = [frm]

    def dfs(s, rem, occ, them):
        if rem == 0:
            return s == to
        for d in range(0 if king else mf, (3 if king else mf + 1) + 1):
            land = JP[s * 4 + d]
            if land < 0 or (occ >> land) & 1:
                continue
            mid = ST[s * 4 + d]
            if not (rem >> mid) & 1:
                continue
            path.append(land)
            if not king and (crown >> land) & 1:
                if rem == (1 << mid) and land == to:
                    return True
            elif dfs(land, rem & ~(1 << mid), occ & ~(1 << mid), them & ~(1 << mid)):
                return True
            path.pop()
        return False

    dfs(frm, caps, occ, them)
    return path


SQN = []
for s in range(32):
    r, f = s >> 2, ((s & 3) << 1) | ((s >> 2) & 1)
    SQN.append("abcdefgh"[f] + str(r + 1))


def choose(position, gply):
    global B, W, K, SIDE, QUIET, GPLY, HASH, NODES, BUDGET, ABORT, SCO, MAT, PCNT
    parts = position.split()
    sqs = parts[0]
    B = W = K = 0
    HASH = 0
    SCO = 0
    MAT = 0
    PCNT = 0
    for i, ch in enumerate(sqs):
        if ch == ".":
            continue
        ci = "bBwW".index(ch)
        SCO += PV[ci][i]
        MAT += MVV[ci]
        PCNT += 1
        if ci < 2:
            B |= 1 << i
        else:
            W |= 1 << i
        if ci & 1:
            K |= 1 << i
        HASH ^= ZK[ci * 32 + i]
    SIDE = 0 if parts[1] == "b" else 1
    if SIDE:
        HASH ^= ZK[128]
    QUIET = int(parts[2])
    GPLY = gply
    us = B if SIDE == 0 else W
    them = W if SIDE == 0 else B
    mv, cp = gen(us, them, K, SIDE)
    if len(mv) == 1:
        return "".join(SQN[x] for x in path_of(mv[0] & 31, (mv[0] >> 5) & 31, cp[0]))
    pieces = B.bit_count() + W.bit_count()
    BUDGET = 6000 if pieces > 19 else 7500 if pieces > 13 else 11000 if pieces > 8 else 17000 if pieces > 4 else 24000
    root = [(m, c, 0) for m, c in zip(mv, cp)]
    best = root[0]
    NODES = 0
    ABORT = False
    d = 1
    while d <= 64:
        alpha = -MATE - 1
        scored = []
        for m, c, _ in root:
            make(m, c)
            s = -neg(d - 1, -MATE - 1, -alpha, 1)
            unmake()
            if ABORT:
                break
            scored.append((m, c, s))
            if s > alpha:
                alpha = s
        if ABORT:
            break
        scored.sort(key=lambda x: -x[2])
        root = scored
        best = scored[0]
        if best[2] >= MATE - 128:
            break
        d += 1
    return "".join(SQN[x] for x in path_of(best[0] & 31, (best[0] >> 5) & 31, best[1]))


def main():
    u = urlparse(os.environ["MAKEFUN_ENV_URL"])
    conn = [None]

    def post(path, body):
        for try_ in range(2):
            try:
                if conn[0] is None:
                    conn[0] = HTTPConnection(u.hostname, u.port, timeout=30)
                conn[0].request("POST", path, json.dumps(body), {"content-type": "application/json"})
                return json.loads(conn[0].getresponse().read())
            except Exception:
                conn[0] = None
                if try_:
                    raise

    while True:
        g = post("/game", {})
        if g.get("status") == "done":
            break
        while g.get("status") == "your_move":
            mv = choose(g["position"], g.get("plies", len(g.get("moves", []))))
            legal = g["legal_moves"]
            if mv not in legal:
                mv = next((x for x in legal if x[:2] == mv[:2] and x[-2:] == mv[-2:]), legal[0])
            g = post("/move", {"game": g["game"], "move": mv})


if __name__ == "__main__":
    main()
