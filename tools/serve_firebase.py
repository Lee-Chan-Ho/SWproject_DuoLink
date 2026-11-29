"""Compatibility launcher for the unified API; Firebase remains explicit opt-in.

Uses the same product entrypoint as serve_api.py. No account, credential, model or
worker is created by this wrapper. Set the documented server environment first.
"""
from serve_api import main

if __name__=='__main__':main()