from decimal import Decimal


class TypeSerializer:
    """Behaves like the real one (plain Python -> {"S": ...} maps), so misuse shows up in tests."""
    def serialize(s, v):
        if isinstance(v, bool): return {"BOOL": v}
        if isinstance(v, str): return {"S": v}
        if isinstance(v, (int, Decimal)): return {"N": str(v)}
        if isinstance(v, list): return {"L": [s.serialize(x) for x in v]}
        if isinstance(v, dict): return {"M": {k: s.serialize(x) for k, x in v.items()}}
        if v is None: return {"NULL": True}
        raise TypeError(f"Unsupported type {type(v)}")
