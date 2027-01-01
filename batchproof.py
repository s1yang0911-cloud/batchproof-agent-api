"""Deterministic, side-effect-free reconciliation for agent-produced tables."""
import hashlib
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal, localcontext

VERSION = "0.1.0"
MAX_ROWS = 1000
MAX_FIELDS = 40
MAX_TEXT = 4096
MAX_ISSUES = 100
MAX_BYTES = 256 * 1024
DECIMAL_PATTERN = re.compile(r"^-?(?:0|[1-9][0-9]{0,29})(?:\.[0-9]{1,18})?$")

class InputError(ValueError):
    pass

def no_duplicates(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise InputError("Duplicate JSON object fields are not supported.")
        result[k] = v
    return result

def bounded_int(s):
    if len(s.lstrip("-")) > 30:
        raise InputError("JSON integer exceeds 30 digits.")
    return int(s)

def load_json(raw):
    if len(raw) > MAX_BYTES:
        raise InputError("Request exceeds 256 KiB.")
    try:
        return json.loads(raw, object_pairs_hook=no_duplicates, parse_int=bounded_int,
                          parse_constant=lambda _: (_ for _ in ()).throw(InputError("Non-finite JSON number.")))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise InputError("Invalid or excessively nested JSON.") from exc

def canonical_hash(data):
    try:
        canonical = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    except (ValueError, TypeError, RecursionError, UnicodeError) as exc:
        raise InputError("Input cannot be represented as canonical UTF-8 JSON.") from exc

def decimal_value(x):
    if type(x) not in (str, int):
        raise ValueError("Use a decimal string or JSON integer.")
    s = str(x)
    if len(s) > 49 or not DECIMAL_PATTERN.fullmatch(s):
        raise ValueError("Decimal exceeds supported format or precision.")
    return Decimal(s)

def format_decimal(x):
    if not x:
        return "0"
    return format(x, "f").rstrip("0").rstrip(".") if "." in format(x, "f") else format(x, "f")

def field_names(raw, label, minimum=0, maximum=20):
    if not isinstance(raw, list) or not minimum <= len(raw) <= maximum:
        raise InputError(f"{label} must be an array with {minimum}–{maximum} names.")
    if any(not isinstance(n,str) or not n or n.strip()!=n or len(n)>100 for n in raw):
        raise InputError(f"{label} contains an invalid field name.")
    if len(set(raw)) != len(raw):
        raise InputError(f"{label} contains duplicate field names.")
    return raw

def scalar_valid(x):
    return x is None or type(x) is bool or (type(x) is int and abs(x)<10**30) or (type(x) is str and len(x)<=MAX_TEXT)

def key_value(x):
    if type(x) is str and x and x.strip() and len(x)<=MAX_TEXT:
        return ("str", x)
    if type(x) is int and abs(x)<=10**30:
        return ("int", x)
    raise ValueError("Key must be a nonblank string or bounded integer.")

def reconcile(req):
    if not isinstance(req, dict):
        raise InputError("Request must be an object.")
    allowed={"source","target","keys","required","measures"}
    if set(req)-allowed:
        raise InputError("Unexpected request fields.")
    keys=field_names(req.get("keys"),"keys",1,4)
    required=field_names(req.get("required",[]),"required",0,20)
    raw_measures=req.get("measures",[])
    if not isinstance(raw_measures,list) or len(raw_measures)>5:
        raise InputError("measures must contain at most 5 objects.")
    measures={}
    for m in raw_measures:
        if not isinstance(m,dict) or set(m)-{"field","absolute_tolerance"} or "field" not in m:
            raise InputError("Invalid measure declaration.")
        field=field_names([m["field"]],"measure field",1,1)[0]
        if field in measures:
            raise InputError("Duplicate measure field.")
        try: tol=decimal_value(m.get("absolute_tolerance","0"))
        except ValueError as exc: raise InputError("Invalid decimal tolerance.") from exc
        if tol<0:
            raise InputError("Tolerance must be nonnegative.")
        measures[field]=tol
    if set(keys)&set(measures):
        raise InputError("Key fields cannot also be measures.")
    needed=list(dict.fromkeys(keys+required+list(measures)))
    issues=[]
    issue_counts=Counter()
    def add(code, table=None, row=None, field=None, other_row=None):
        issue_counts[code]+=1
        if len(issues)<MAX_ISSUES:
            item={"code":code}
            if table is not None: item["table"]=table
            if row is not None: item["row"]=row
            if field is not None: item["field"]=field
            if other_row is not None: item["other_row"]=other_row
            issues.append(item)
    def parse_table(table):
        rows=req.get(table)
        if not isinstance(rows,list) or len(rows)>MAX_ROWS:
            raise InputError(f"{table} must be an array of at most {MAX_ROWS} records.")
        index=defaultdict(list)
        totals={m:Decimal(0) for m in measures}
        invalid_totals=set()
        invalid_rows=0
        for i,r in enumerate(rows,1):
            if not isinstance(r,dict) or len(r)>MAX_FIELDS:
                raise InputError(f"{table} row {i} must be a bounded object.")
            if any(not isinstance(n,str) or len(n)>100 or not scalar_valid(v) for n,v in r.items()):
                raise InputError(f"{table} row {i} contains an unsupported field or value.")
            good=True
            for field in needed:
                if field not in r or r[field] is None or (type(r[field]) is str and not r[field].strip()):
                    add("MISSING_REQUIRED",table,i,field)
                    good=False
            try: key=tuple(key_value(r.get(k)) for k in keys)
            except ValueError:
                add("INVALID_KEY",table,i)
                key=None
                good=False
            values={}
            for field in measures:
                try: val=decimal_value(r.get(field))
                except ValueError:
                    add("INVALID_DECIMAL",table,i,field)
                    invalid_totals.add(field)
                    good=False
                    continue
                values[field]=val
                totals[field]+=val
            if not good: invalid_rows+=1
            if key is not None: index[key].append((i,values,good))
        duplicates=0
        for group in index.values():
            if len(group)>1:
                duplicates+=len(group)-1
                for i,_,_ in group[1:]: add("DUPLICATE_KEY",table,i,other_row=group[0][0])
        return rows,index,totals,invalid_totals,invalid_rows,duplicates
    with localcontext() as ctx:
        ctx.prec=100
        S,si,st,sbad,sinv,sdup=parse_table("source")
        T,ti,tt,tbad,tinv,tdup=parse_table("target")
        source_only=target_only=matched=compared=0
        for key,group in si.items():
            if key not in ti:
                source_only+=1; add("MISSING_IN_TARGET","source",group[0][0])
            else:
                matched+=1
                if len(group)==1 and len(ti[key])==1:
                    sr,sv,sg=group[0]; tr,tv,tg=ti[key][0]
                    if sg and tg:
                        compared+=1
                        for field,tolerance in measures.items():
                            if abs(sv[field]-tv[field])>tolerance:
                                add("MEASURE_MISMATCH","source",sr,field,other_row=tr)
        for key,group in ti.items():
            if key not in si:
                target_only+=1;add("UNEXPECTED_IN_TARGET","target",group[0][0])
        totals={}
        for field,tolerance in measures.items():
            if field in sbad or field in tbad:
                totals[field]={"status":"not_comparable","reason":"invalid_or_missing_measure"}
            else:
                delta=tt[field]-st[field]
                totals[field]={"status":"match" if abs(delta)<=tolerance else "mismatch",
                     "source":format_decimal(st[field]),"target":format_decimal(tt[field]),
                     "delta_target_minus_source":format_decimal(delta),
                     "absolute_tolerance":format_decimal(tolerance)}
                if abs(delta)>tolerance: add("TOTAL_MISMATCH",field=field)
        issue_total=sum(issue_counts.values())
        return {"version":VERSION,"verdict":"pass" if issue_total==0 else "fail",
            "scope":"supplied_rows_only","source_sha256":canonical_hash(S),"target_sha256":canonical_hash(T),
            "rules_sha256":canonical_hash({"keys":keys,"required":required,"measures":[{"field":m,"absolute_tolerance":format_decimal(t)} for m,t in measures.items()]}),
            "counts":{"source_rows":len(S),"target_rows":len(T),"source_unique_keys":len(si),
                "target_unique_keys":len(ti),"matched_keys":matched,"compared_unique_valid_keys":compared,
                "source_only_keys":source_only,"target_only_keys":target_only,
                "source_duplicate_rows":sdup,"target_duplicate_rows":tdup,
                "source_invalid_rows":sinv,"target_invalid_rows":tinv},
            "totals":totals,"issue_counts":dict(sorted(issue_counts.items())),
            "issues":issues,"issue_total":issue_total,"issues_truncated":issue_total>len(issues),
            "limitations":["Checks only supplied data and declared rules, not real-world truth.",
                "Measure fields use exact base-10 arithmetic; tolerance applies separately to each row and aggregate.",
                "Duplicate or invalid key rows are not compared as unique pairs; sums include all valid numeric cells.",
                "No source rows, raw keys, or cell values are echoed in issue records. Aggregate values and hashes are returned."]}
