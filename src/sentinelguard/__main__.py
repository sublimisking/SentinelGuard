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

    return main(revived=guard.REVIVE_ARG in args)


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
