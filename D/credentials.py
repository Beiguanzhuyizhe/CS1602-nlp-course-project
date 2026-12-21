"""Read local credentials without returning them in diagnostics."""
import os
from pathlib import Path
import re


def validate_key(value):
    value = value.strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{24,512}', value):
        raise ValueError('invalid credential format')
    return value


def read_key(name):
    direct = os.environ.get(name + '_API_KEY', '').strip()
    if direct:
        return validate_key(direct)
    filename = os.environ.get(name + '_API_KEY_FILE', '').strip()
    if not filename:
        raise KeyError(name + '_API_KEY_FILE')
    text = Path(filename).read_text(encoding='utf-8-sig')
    tokens = re.findall(r'(?<![\w/])[\w-]{24,}', text, re.ASCII)
    if len(tokens) != 1:
        raise ValueError('invalid credential file')
    return validate_key(tokens[0])
