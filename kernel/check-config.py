#!/usr/bin/env python3
"""Every option a layer asks for must be in the finished .config.

Kconfig drops an option silently when something it depends on is missing.
Usage: check-config.py <asked fragment> <finished .config>
"""
import re
import sys

LINE = re.compile(r'^(?:(CONFIG_\w+)=(.*?)|# (CONFIG_\w+) is not set)\s*$')


def read(path):
    values = {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            m = LINE.match(line)
            if m:
                values[m[1] or m[3]] = m[2] if m[1] else 'n'
    return values


def main():
    asked, got = read(sys.argv[1]), read(sys.argv[2])
    wrong = [(k, v, got.get(k, 'n')) for k, v in sorted(asked.items()) if got.get(k, 'n') != v]
    for name, want, have in wrong:
        print(f'{name}: asked {want}, got {have}')
    print(f'check-config: {len(asked)} asked, {len(wrong)} not honoured')
    return 1 if wrong else 0


if __name__ == '__main__':
    sys.exit(main())
