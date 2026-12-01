"""Run the single product API. Settings are explicit process environment variables."""
import argparse
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
import uvicorn


def build_server(host='127.0.0.1', port=8000):
    return uvicorn.Server(uvicorn.Config('app.main:app',host=host,port=port,workers=1,
                                        lifespan='on',access_log=False))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host',default='127.0.0.1')
    parser.add_argument('--port',type=int,default=8000)
    args=parser.parse_args()
    if not 1<=args.port<=65535:parser.error('Use port 1..65535')
    build_server(args.host,args.port).run()


if __name__=='__main__':main()