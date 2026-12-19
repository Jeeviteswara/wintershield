"""Minimal in-memory stand-in for boto3 DynamoDB + Cognito, used only by tests/test_flow.py.
Supports the expression forms WinterShield uses (SET/REMOVE, arithmetic, list_append, if_not_exists,
attribute_(not_)exists, comparisons, IN, AND) and all-or-nothing TransactWriteItems."""
import re, copy
from decimal import Decimal
TABLES = {}
SCHEMA = {}  # name -> key names
class CondFail(Exception): pass
class TxCancel(Exception):
    def __init__(self): self.response = {"CancellationReasons": []}
class Exc:
    TransactionCanceledException = TxCancel
    ConditionalCheckFailedException = CondFail
    ProvisionedThroughputExceededException = type("PTE",(Exception,),{})
    UsernameExistsException = type("UEE",(Exception,),{})

def _key(name, item):
    return tuple(item[k] for k in SCHEMA[name])

def _split(expr, sep=","):
    out, depth, cur = [], 0, ""
    for ch in expr:
        if ch == "(": depth += 1
        if ch == ")": depth -= 1
        if ch == sep and depth == 0: out.append(cur); cur = ""
        else: cur += ch
    out.append(cur); return [x.strip() for x in out if x.strip()]

def _val(tok, item, names, values):
    tok = tok.strip()
    m = re.match(r"if_not_exists\((.+),(.+)\)$", tok)
    if m:
        a = _path(m.group(1).strip(), names)
        return item[a] if a in item else _val(m.group(2), item, names, values)
    m = re.match(r"list_append\((.+),(.+)\)$", tok)
    if m: return list(_val(m.group(1), item, names, values) or []) + list(_val(m.group(2), item, names, values))
    if tok.startswith(":"): return copy.deepcopy(values[tok])
    return item.get(_path(tok, names))

def _path(tok, names): return names.get(tok, tok) if tok.startswith("#") else tok

def _arith(expr, item, names, values):
    parts = re.split(r"\s([+-])\s", expr)
    v = _val(parts[0], item, names, values)
    for i in range(1, len(parts), 2):
        w = _val(parts[i+1], item, names, values)
        v = v + w if parts[i] == "+" else v - w
    return v

def update(item, expr, names, values):
    sections = re.split(r"\b(SET|REMOVE)\b", expr)
    mode = None
    for s in sections:
        s = s.strip()
        if s in ("SET", "REMOVE"): mode = s; continue
        if not s: continue
        for clause in _split(s):
            if mode == "SET":
                lhs, rhs = clause.split("=", 1)
                item[_path(lhs.strip(), names)] = _arith(rhs.strip(), item, names, values)
            else:
                item.pop(_path(clause, names), None)

def cond(item, expr, names, values):
    if not expr: return True
    for part in re.split(r"\sAND\s", expr):
        part = part.strip()
        m = re.match(r"attribute_not_exists\((.+)\)$", part)
        if m:
            if _path(m.group(1), names) in item: return False
            continue
        m = re.match(r"attribute_exists\((.+)\)$", part)
        if m:
            if _path(m.group(1), names) not in item: return False
            continue
        m = re.match(r"(.+)\sIN\s\((.+)\)$", part)
        if m:
            v = _val(m.group(1), item, names, values)
            if v not in [values[x.strip()] for x in m.group(2).split(",")]: return False
            continue
        m = re.match(r"(.+?)\s*(>=|<=|=|<|>)\s*(.+)$", part)
        a, op, b = _val(m.group(1), item, names, values), m.group(2), _val(m.group(3), item, names, values)
        if a is None: return False
        ok = {"=": a == b, ">=": a >= b, "<=": a <= b, "<": a < b, ">": a > b}[op]
        if not ok: return False
    return True

class Batch:
    def __init__(s, t): s.t = t
    def __enter__(s): return s
    def __exit__(s, *a): pass
    def put_item(s, Item): s.t.put_item(Item=Item)
    def delete_item(s, Key): s.t.delete_item(Key=Key)

class Table:
    def __init__(s, name): s.name = name; TABLES.setdefault(name, {})
    @property
    def d(s): return TABLES[s.name]
    def get_item(s, Key): 
        it = s.d.get(_key(s.name, Key)); return {"Item": copy.deepcopy(it)} if it else {}
    def put_item(s, Item, ConditionExpression=None, **k): s.d[_key(s.name, Item)] = copy.deepcopy(Item)
    def delete_item(s, Key): s.d.pop(_key(s.name, Key), None)
    def update_item(s, Key, UpdateExpression, ExpressionAttributeValues=None, ConditionExpression=None, ExpressionAttributeNames=None):
        k = _key(s.name, Key); it = copy.deepcopy(s.d.get(k, dict(Key)))
        if not cond(it if k in s.d else {}, ConditionExpression, ExpressionAttributeNames or {}, ExpressionAttributeValues or {}): raise CondFail()
        update(it, UpdateExpression, ExpressionAttributeNames or {}, ExpressionAttributeValues or {}); s.d[k] = it
    def scan(s, **kw): return {"Items": copy.deepcopy(list(s.d.values()))}
    def query(s, KeyConditionExpression, IndexName=None, ScanIndexForward=True, Limit=None, **kw):
        kc = KeyConditionExpression
        items = [i for i in s.d.values() if i.get(kc.name) == kc.value]
        sortk = {"byCustomer": "createdAt", "byBranch": "createdAt"}.get(IndexName) or (SCHEMA[s.name][1] if len(SCHEMA[s.name]) > 1 else None)
        if sortk: items.sort(key=lambda i: i.get(sortk, ""), reverse=not ScanIndexForward)
        if Limit: items = items[:Limit]
        return {"Items": copy.deepcopy(items)}
    def batch_writer(s): return Batch(s)

class Client:
    exceptions = Exc
    def transact_write_items(s, TransactItems):
        # Like the real resource client: values must be plain Python, not pre-typed {"S": ...} maps.
        def check(v):
            if isinstance(v, dict):
                if len(v) == 1 and next(iter(v)) in ("S", "N", "M", "L", "BOOL", "NULL", "SS", "NS"):
                    raise ValueError(f"pre-serialized DynamoDB value {v!r}: would be stored as a map")
                for x in v.values(): check(x)
            elif isinstance(v, list):
                for x in v: check(x)
        for op in TransactItems:
            (_, p), = op.items()
            for part in ("Item", "Key", "ExpressionAttributeValues"):
                check(p.get(part, {}))
            # Like real DynamoDB: every #name and :value given must appear in an expression.
            text = " ".join(p.get(k, "") for k in ("UpdateExpression", "ConditionExpression"))
            for part in ("ExpressionAttributeNames", "ExpressionAttributeValues"):
                for k in p.get(part, {}):
                    if not re.search(re.escape(k) + r"(?![A-Za-z0-9_])", text):
                        raise ValueError(f"{part} unused in expressions: {k}")
        if len(TransactItems) > 100:
            raise ValueError("TransactWriteItems allows at most 100 actions")
        seen = set()
        for op in TransactItems:
            (_, p), = op.items()
            k = (p["TableName"], _key(p["TableName"], p.get("Item") or p["Key"]))
            if k in seen:
                raise ValueError(f"Transaction request cannot include multiple operations on one item: {k}")
            seen.add(k)
        staged = {}
        def cur(t, k): return staged.get((t, k), TABLES[t].get(k))
        for op in TransactItems:
            (kind, p), = op.items()
            t = p["TableName"]; names = p.get("ExpressionAttributeNames", {}); vals = p.get("ExpressionAttributeValues", {})
            if kind == "Put":
                k = _key(t, p["Item"]); ex = cur(t, k) or {}
                if not cond(ex, p.get("ConditionExpression"), names, vals): raise TxCancel()
                staged[(t, k)] = copy.deepcopy(p["Item"])
            elif kind == "Update":
                k = _key(t, p["Key"]); ex = cur(t, k)
                if not cond(ex or {}, p.get("ConditionExpression"), names, vals): raise TxCancel()
                it = copy.deepcopy(ex or dict(p["Key"])); update(it, p["UpdateExpression"], names, vals); staged[(t, k)] = it
            elif kind == "Delete":
                k = _key(t, p["Key"]); staged[(t, k)] = None
        for (t, k), v in staged.items():
            if v is None: TABLES[t].pop(k, None)
            else: TABLES[t][k] = v

class Resource:
    meta = type("M", (), {"client": Client()})()
    def Table(s, n): return Table(n)
def resource(n): return Resource()
class Cog:
    exceptions = Exc
    def __getattr__(s, n): return lambda **k: {"User": {"Attributes": [{"Name": "sub", "Value": "sub-x"}]}}
def client(n): return Cog()
