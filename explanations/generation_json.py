"""Strict JSON parsing for local generation, preserving literal math escapes."""
import json
import re

def _parse_json(text):
    text = text.strip()
    # Some converted tokenizers render their final chat marker as literal text.
    text = re.sub(r'(?:<\|im_end\|>|<\|endoftext\|>)\s*$', '', text).strip()
    if text.startswith('```'):
        text = re.sub(r'^```(?:json)?\s*', '', text)
        text = re.sub(r'\s*```$', '', text)
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError('Expected a JSON object')
    return value


def parse_generation_json(text):
    """Preserve literal math backslashes; never repair truncation or structure."""
    strict_parse = _parse_json
    try:
        return strict_parse(text)
    except json.JSONDecodeError as error:
        if not error.msg.startswith('Invalid \\escape'):
            raise
    repaired=[];i=0
    while i<len(text):
        if text[i]=='\\' and i+1<len(text):
            if text[i+1] not in '"\\/bfnrtu':
                repaired.append('\\\\');i+=1;continue
            repaired.append(text[i:i+2]);i+=2;continue
        repaired.append(text[i]);i+=1
    return strict_parse(''.join(repaired))
