#!/usr/bin/env python3
"""Decrypt an ITPBENC2 archive to its tar.gz payload. This is not a Restore tool."""
import argparse, getpass
from pathlib import Path
from backup_engine.engine import decrypt_archive

def main():
    p=argparse.ArgumentParser(description='Decrypt an ITPanel-Backup archive (does not restore it).')
    p.add_argument('archive',type=Path); p.add_argument('--output',type=Path)
    a=p.parse_args(); out=a.output or a.archive.with_suffix('')
    secret=getpass.getpass('Backup encryption passphrase: ')
    decrypt_archive(a.archive,out,secret)
    print(f'Decrypted archive written to: {out}')
if __name__=='__main__': main()
