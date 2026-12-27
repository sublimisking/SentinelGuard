"""Paketin ve kurulu exe'nin giris noktasi.

Bekci surec arayuzu ve kamera kutuphanesini yuklemesin diye agir importlar
yalnizca uygulama acilirken yapilir.
"""

import sys

from sentinelguard.core import guard


def run(args):
    if args[:1] in ([guard.LAUNCH_ARG], [guard.WATCH_ARG]):
        return guard.main(args)

    from sentinelguard.main import main

    dead = args[1] if args[:1] == [guard.REVIVE_ARG] and args[1:2] and args[1].isdigit() else None
    return main(revived_from=int(dead) if dead else None)


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
