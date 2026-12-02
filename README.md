[![make.fun · tiny-checkers-01-run-20261201](https://make.fun/badge/tiny-checkers-01-run-20261201.svg)](https://make.fun/bounty/tiny-checkers-01-run-20261201?utm_source=github&utm_medium=readme&utm_campaign=tiny-checkers-01-run-20261201)
[![rank](https://make.fun/badge/tiny-checkers-01-run-20261201/Vibibiys/tiny-checkers-entry/rank.svg)](https://make.fun/bounty/tiny-checkers-01-run-20261201/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=tiny-checkers-01-run-20261201)
[![reward](https://make.fun/badge/tiny-checkers-01-run-20261201/Vibibiys/tiny-checkers-entry/reward.svg)](https://make.fun/bounty/tiny-checkers-01-run-20261201?utm_source=github&utm_medium=readme&utm_campaign=tiny-checkers-01-run-20261201)

# Tiny Checkers Engine

A checkers (8x8 English draughts) engine in a single Python file of at
most 4,096 bytes, written for make.fun's tiny-checkers-01 competition.

`main.py` is the whole engine: bitboard move generation, negamax search
with alpha-beta pruning, a transposition table, capture extensions and
iterative deepening under a fixed node budget (never a clock, so replays
match move for move). It plays its games through the contest env at
MAKEFUN_ENV_URL: POST /game serves the game in play, POST /move plays
a move, and it exits when the env answers status "done".

## How it plays

Men are worth 100 and kings 175. On top of material it scores how far
each man has advanced, control of the centre, mobility counted from the
move generator's own step masks, and a small bonus for keeping trades
even when ahead. Captures are always searched deeper than quiet moves,
and a draw is treated as slightly bad for the side that is ahead, so
the engine keeps pressing instead of shuffling.

## Files

- `main.py` — the packed engine, the file the contest runs.
- `engine.py` — the same engine as readable source, kept in this folder
  uncommitted. `main.py` is made from it with the kit's compress
  command; the two play move-for-move identical games.
- `LICENSE` — MIT.

Local testing: the move generator was cross-checked against a port of
the contest referee on 300 random positions (moves, captured sets and
full jump paths all matched), and a full local trial on the contest
ladder put the engine at about 1208 BayesElo.

MIT licensed, see LICENSE.
