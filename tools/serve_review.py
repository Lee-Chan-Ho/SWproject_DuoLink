"""Run the unified API for review endpoints; default auth remains closed.

The original one-use local operator console is retained under an explicit
--standalone flag for isolated development. It is not the product API server.
"""
import argparse
import os
import sys
from serve_api import build_server


def main():
    if '--standalone' in sys.argv:
        sys.argv.remove('--standalone')
        from serve_review_standalone import main as standalone
        standalone()
        return
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database')
    parser.add_argument('--assets')
    parser.add_argument('--port',type=int,default=8766)
    args=parser.parse_args()
    if not 1024<=args.port<=65535:parser.error('Use port 1024..65535')
    if args.database:os.environ['DUOLINK_DATABASE_PATH']=args.database
    if args.assets:os.environ['DUOLINK_ASSET_DIRECTORY']=args.assets
    os.environ['DUOLINK_GENERATION']='1'
    build_server('127.0.0.1',args.port).run()


if __name__=='__main__':main()