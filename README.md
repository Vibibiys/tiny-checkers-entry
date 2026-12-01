# Tiny Checkers Engine

A checkers (8x8 English draughts) engine in a single Python file of at
most 4,096 bytes, written for make.fun's tiny-checkers-01 competition.

`main.py` is the whole engine: bitboard move generation, negamax search
with alpha-beta pruning, a transposition table, capture extensions and
iterative deepening under a fixed node budget (never a clock, so replays
match move for move). It plays its games through the contest env at
MAKEFUN_ENV_URL: POST /game serves the game in play, POST /move plays
a move, and it exits when the env answers status "done".

MIT licensed, see LICENSE.
