"""Paper-trading bot for the pump.fun bonding-curve replay (agent-fun/replay/v2).

The strategy lives in strategy.py; this file is only the entrypoint the grader runs
as ``python3 -P -s /bot/main.py``. The bot reads one hello, then one batch per slot
from stdin, and answers each batch with its orders for that slot.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import makefun_bot  # noqa: E402
from strategy import create_strategy  # noqa: E402

if __name__ == "__main__":
    makefun_bot.run(create_strategy())
