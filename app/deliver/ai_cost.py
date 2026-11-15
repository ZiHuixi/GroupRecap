"""Local estimates, updatable public prices and provider-reported usage.

Only prices are downloaded. Prompts and credentials never enter the price feed
or ledger. Cached tokens are partitions of total input, reasoning of output.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from functools import lru_cache
import hashlib
import base64
import json
import math
from pathlib import Path
import re
from statistics import median
from urllib.request import Request, urlopen

PRICE_URL = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
DATA = Path(__file__).with_name("ai_data")
RATE_KEYS = ("input", "output", "cacheRead", "cacheWrite")


def now():
    return datetime.now(timezone.utc).isoformat()


def service_id(base_url):
    from .ai import DEFAULT_BASE_URL
    return hashlib.sha256((base_url or DEFAULT_BASE_URL).rstrip("/").encode()).hexdigest()[:20]


def number(value, low=0, high=1e12):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError("价格和估算参数必须是范围内的有限非负数")
    return value


def options(value=None):
    value = value or {}
    if not isinstance(value, dict):
        raise ValueError("成本配置必须是对象")
    rates = value.get("rates") or {}
    if not isinstance(rates, dict) or set(rates) - set(RATE_KEYS):
        raise ValueError("价格字段无效")
    currency = value.get("currency", "USD")
    if currency not in ("USD", "CNY", "EUR", "JPY", "GBP"):
        raise ValueError("不支持此计价币种")
    tokenizer = value.get("tokenizer", "auto")
    if tokenizer not in ("auto", "o200k_base", "cl100k_base"):
        raise ValueError("不支持此分词器")
    mode = value.get("cacheMode", "history")
    if mode not in ("history", "manual", "none"):
        raise ValueError("缓存估算方式无效")
    read = number(value.get("cacheReadRatio", 0), high=1)
    write = number(value.get("cacheWriteRatio", 0), high=1)
    if read + write > 1:
        raise ValueError("缓存读写比例之和不能超过 100%")
    source = value.get("source", "custom")
    if not isinstance(source, str) or len(source) > 250:
        raise ValueError("价格来源无效")
    return {"rates": {key: number(rates[key]) if rates.get(key) is not None else None for key in RATE_KEYS},
            "currency": currency, "tokenizer": tokenizer, "cacheMode": mode,
            "cacheReadRatio": read, "cacheWriteRatio": write,
            "outputTokenRatio": number(value.get("outputTokenRatio", 1.5), low=.1, high=10),
            "outputFillRatio": number(value.get("outputFillRatio", .75), low=.1, high=1),
            "reasoningTokens": number(value.get("reasoningTokens", 0), high=1000000),
            "source": source}


def _normalize_prices(raw):
    fields = {"input": "input_cost_per_token", "output": "output_cost_per_token",
              "cacheRead": "cache_read_input_token_cost", "cacheWrite": "cache_creation_input_token_cost"}
    models = []
    for name, entry in raw.items():
        if not isinstance(entry, dict) or entry.get("mode") not in ("chat", "completion"):
            continue
        def rates(suffix=""):
            return {key: float(Decimal(str(number(entry[field + suffix], high=1000))) * 1000000)
                    if entry.get(field + suffix) is not None else None for key, field in fields.items()}
        try:
            base = rates()
            if base["input"] is None or base["output"] is None:
                continue
            thresholds = sorted({int(m.group(1)) * 1000 for key in entry
                                 if (m := re.fullmatch(r"(?:input|output)_cost_per_token_above_(\d+)k_tokens", key))})
            tiers = [{"above": threshold, "rates": rates("_above_%dk_tokens" % (threshold // 1000))}
                     for threshold in thresholds]
        except ValueError:
            continue
        models.append({"id": name, "provider": entry.get("litellm_provider", ""), "rates": base,
                       "tiers": tiers, "currency": "USD"})
    if not models:
        raise ValueError("价格数据没有可用的文本模型")
    return {"updatedAt": now(), "source": PRICE_URL, "models": sorted(models, key=lambda row: row["id"])}


def catalog(db):
    saved = db.get_setting("ai_price_catalog")
    if saved:
        return saved
    path = DATA / "prices.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"models": [], "updatedAt": None, "source": PRICE_URL}


def refresh_catalog(db):
    try:
        with urlopen(Request(PRICE_URL, headers={"User-Agent": "GroupReport-prices"}), timeout=25) as response:
            raw = response.read(16 * 1024 * 1024 + 1)
        if len(raw) > 16 * 1024 * 1024:
            raise ValueError
        data = _normalize_prices(json.loads(raw))
    except Exception:
        raise ValueError("价格更新失败，原有本地价格已保留") from None
    db.set_setting("ai_price_catalog", data)
    return data


def resolved_options(db, value):
    cfg = options(value)
    price_model = (value or {}).get("priceModel")
    if price_model:
        if not isinstance(price_model, str):
            raise ValueError("价格模型无效")
        entry = next((row for row in catalog(db)["models"] if row["id"] == price_model), None)
        if entry is None:
            raise ValueError("价格模型不存在，请更新价格表或填写自定义价格")
        cfg.update(rates=entry["rates"], tiers=entry.get("tiers", []), currency="USD",
                   source="LiteLLM: " + price_model, priceModel=price_model)
    return cfg


@lru_cache(maxsize=2)
def _encoding(name):
    import tiktoken
    import tiktoken_ext.openai_public as public
    # Bundled vocabulary makes estimation work on a fresh offline install.
    # Temporarily replacing library globals would race; construct from its
    # published constants instead, reading only the bundled vocabulary.
    path = DATA / (name + ".tiktoken")
    if not path.exists():
        return tiktoken.get_encoding(name)
    pattern = (r"'(?i:[sdmt]|ll|ve|re)|[^\r\n\p{L}\p{N}]?+\p{L}++|\p{N}{1,3}+| ?[^\s\p{L}\p{N}]++[\r\n]*+|\s++$|\s*[\r\n]|\s+(?!\S)|\s" if name == "cl100k_base" else "|".join([
        r"[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]*[\p{Ll}\p{Lm}\p{Lo}\p{M}]+(?i:'s|'t|'re|'ve|'m|'ll|'d)?",
        r"[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]+[\p{Ll}\p{Lm}\p{Lo}\p{M}]*(?i:'s|'t|'re|'ve|'m|'ll|'d)?",
        r"\p{N}{1,3}", r" ?[^\s\p{L}\p{N}]+[\r\n/]*", r"\s*[\r\n]+", r"\s+(?!\S)", r"\s+"]))
    special = {public.ENDOFTEXT: 100257, public.FIM_PREFIX: 100258, public.FIM_MIDDLE: 100259,
               public.FIM_SUFFIX: 100260, public.ENDOFPROMPT: 100276} if name == "cl100k_base" else {public.ENDOFTEXT: 199999, public.ENDOFPROMPT: 200018}
    ranks = {base64.b64decode(token): int(rank) for token, rank in
             (line.split() for line in path.read_bytes().splitlines() if line)}
    return tiktoken.Encoding(name=name, pat_str=pattern, mergeable_ranks=ranks, special_tokens=special)


def token_count(messages, model, tokenizer="auto"):
    name, method = tokenizer, "指定分词器近似计数"
    if name == "auto":
        try:
            import tiktoken
            name = tiktoken.model.encoding_name_for_model(model)
            if name not in ("o200k_base", "cl100k_base"):
                name = "o200k_base"
            method = "模型分词器计数（含估计的消息包装）"
        except (KeyError, ImportError):
            name, method = "o200k_base", "通用分词器近似计数，需实测校准"
    try:
        enc = _encoding(name)
        count = sum(len(enc.encode(m["content"], disallowed_special=())) + len(enc.encode(m["role"])) + 3 for m in messages) + 3
    except Exception:
        count = math.ceil(sum(len(m["content"].encode("utf-8")) for m in messages) / 2) + 12
        method = "分词器不可用，按 UTF-8 字节保守估算"
    return count, method, name


def _mapping(value):
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if isinstance(value, dict):
        return value
    return vars(value) if hasattr(value, "__dict__") else {}


def normalize_usage(response):
    response = _mapping(response)
    usage = _mapping(response.get("usage"))
    def count(*values):
        return next((int(v) for v in values if type(v) in (int, float) and math.isfinite(v) and v >= 0), None)
    details = _mapping(usage.get("prompt_tokens_details") or usage.get("input_tokens_details"))
    output_details = _mapping(usage.get("completion_tokens_details") or usage.get("output_tokens_details"))
    read = count(details.get("cached_tokens"), usage.get("cache_read_input_tokens"), usage.get("prompt_cache_hit_tokens"), usage.get("cached_tokens"))
    write = count(details.get("cache_creation_tokens"), details.get("cache_write_tokens"), usage.get("cache_creation_input_tokens"))
    prompt = count(usage.get("prompt_tokens"))
    inp = count(usage.get("input_tokens"))
    # Anthropic's input_tokens excludes cache reads/writes; OpenAI totals include them.
    if prompt is not None:
        inp = prompt
    elif inp is not None and ("cache_read_input_tokens" in usage or "cache_creation_input_tokens" in usage):
        inp += (read or 0) + (write or 0)
    if inp is None and usage.get("prompt_cache_miss_tokens") is not None:
        miss = count(usage.get("prompt_cache_miss_tokens"))
        inp = miss + (read or 0) if miss is not None else None
    out = count(usage.get("completion_tokens"), usage.get("output_tokens"))
    reasoning = count(output_details.get("reasoning_tokens"), usage.get("reasoning_tokens"))
    if inp is not None and (read or 0) + (write or 0) > inp:
        inp = None  # Inconsistent provider accounting must not produce negative charges.
    return {"input": inp, "output": out, "cacheRead": read, "cacheWrite": write,
            "reasoning": reasoning, "reported": inp is not None and out is not None}


def charge(usage, cfg):
    rates = dict(cfg["rates"])
    for tier in cfg.get("tiers", []):
        if (usage.get("input") or 0) > tier["above"]:
            rates.update({k: v for k, v in tier["rates"].items() if v is not None})
    inp, out = usage.get("input"), usage.get("output")
    read, write = usage.get("cacheRead"), usage.get("cacheWrite")
    amounts = {"input": max(0, (inp or 0) - (read or 0) - (write or 0)),
               "output": out or 0, "cacheRead": read or 0, "cacheWrite": write or 0}
    parts = {k: float(Decimal(str(amounts[k])) * Decimal(str(rates[k])) / 1000000)
             if rates[k] is not None else (0 if amounts[k] == 0 else None) for k in RATE_KEYS}
    subtotal = float(sum((Decimal(str(v)) for v in parts.values() if v is not None), Decimal(0)))
    complete = inp is not None and out is not None and all(v is not None for v in parts.values())
    # Unreported caches cannot be silently equated to zero. Show a baseline only.
    cache_known = read is not None and write is not None
    return {"total": subtotal if complete and cache_known else None,
            "baseline": subtotal if complete else None, "parts": parts, "currency": cfg["currency"],
            "complete": complete and cache_known, "rates": rates}


def provider_history(db, model, base_url):
    sid = service_id(base_url)
    return [r for r in db.list_ai_requests(limit=1000) if r.get("model") == model and r.get("serviceId") == sid
            and (r.get("usage") or {}).get("reported")]


def matching_history(db, model, base_url):
    return [r for r in provider_history(db, model, base_url) if r.get("scope") != "image"]


def quantile(values, fraction):
    values = sorted(values)
    if not values:
        return 0
    position = (len(values)-1)*fraction
    lo, hi = math.floor(position), math.ceil(position)
    return values[lo]+(values[hi]-values[lo])*(position-lo)


def estimate_basis(batch, model, cfg):
    from .ai import request_messages
    raw, method, encoding = token_count(request_messages(batch), model, cfg["tokenizer"])
    owners = {t.get('member', '') for t in batch}
    overhead = token_count([{"role": "assistant", "content": json.dumps({"items": [{"id": t["id"], "text": ""} for t in batch]})}], model, cfg["tokenizer"])[0]
    return {'slots': len(batch), 'rawInputTokens': raw, 'outputMaxChars': sum(t['slot']['maxChars'] for t in batch),
            'outputTargetChars': sum(t['slot'].get('targetChars', t['slot']['maxChars']) for t in batch),
            'outputOverhead': overhead, 'method': method, 'encoding': encoding,
            'profile': {'kind': 'group' if owners == {''} else 'multi' if len(owners)>1 else 'person',
                        'owners': len(owners), 'content': any(t.get('contentEvidence') for t in batch),
                        'images': any(any('images' in e for e in t.get('contentEvidence', [])) for t in batch)}}


def similar_history(basis, history):
    result = []
    for row in history:
        if row.get('scope') == 'image' or row.get('status') in ('invalid_output', 'partial_output'):
            continue
        old = row.get('calibration') or row.get('estimate', {})
        slots = row.get('slots', old.get('slots', 0))
        if not slots or not .5 <= slots/max(1, basis['slots']) <= 2:
            continue
        profile = old.get('profile')
        if profile:
            if any(profile.get(k) != basis['profile'][k] for k in ('kind', 'content', 'images')):
                continue
        else:
            # Old records lack content metadata. Never transfer single-slot or
            # single-person reasoning ratios to a whole multi-person request.
            kind = {'group': 'group', 'person': 'person'}.get(row.get('scope'), 'multi' if slots>9 else 'person')
            if kind != basis['profile']['kind']:
                continue
        if (row.get('usage') or {}).get('reported'):
            result.append(row)
    modern = [r for r in result if r.get('calibration')]
    return (modern if len(modern)>=5 else result)[:40]


def _prediction(basis, cfg, history):
    samples = similar_history(basis, history)
    raw = basis['rawInputTokens']
    factors = [r['usage']['input']/r['rawInputTokens'] for r in samples if r.get('rawInputTokens')
               and r.get('estimate', {}).get('method') == basis['method'] and r.get('estimate', {}).get('encoding') == basis['encoding']]
    coherent = len(factors)>=5 and quantile(factors, .9)/max(.01, quantile(factors, .1)) <= 1.25
    # A mixed/unknown tokenizer route must not globally shrink every input.
    middle = median(factors) if coherent else 1
    low = quantile(factors, .1) if factors else .75
    high = quantile(factors, .9) if factors else 1.5
    if not coherent:
        low, high = min(low, .75), max(high, 1.5)
    ins = [math.ceil(raw*min(low, middle)), math.ceil(raw*middle), math.ceil(raw*max(high, middle))]
    maximum, overhead = basis['outputMaxChars'], basis['outputOverhead']
    default_visible = basis['outputTargetChars']*cfg['outputTokenRatio']*cfg['outputFillRatio']+overhead
    visible_factors, reasoning, combined = [], [], []
    for row in samples:
        old, usage = row.get('calibration') or row.get('estimate', {}), row['usage']
        chars = row.get('outputMaxChars') or old.get('outputMaxChars')
        if not chars:
            continue
        if usage.get('reasoning') is not None and usage['reasoning'] <= usage['output']:
            old_overhead = old.get('outputOverhead', overhead*row.get('slots', 1)/max(1, basis['slots']))
            visible_factors.append(max(0, usage['output']-usage['reasoning']-old_overhead)/chars)
            reasoning.append(usage['reasoning'])
        else:
            # Missing reasoning is unknown, not zero. Keep these total-output
            # samples as envelopes without adding a second reasoning allowance.
            combined.append(usage['output']/chars)
    if visible_factors:
        visible = [overhead+maximum*quantile(visible_factors, p) for p in (.1, .5, .9)]
        reserve = [quantile(reasoning, p) for p in (.1, .5, .9)]
        outs = [math.ceil(v+r) for v, r in zip(visible, reserve)]
        if combined:
            outs[0] = min(outs[0], math.ceil(maximum*quantile(combined, .1)))
            outs[2] = max(outs[2], math.ceil(maximum*quantile(combined, .9)))
        if len(samples)<5:
            outs[0] = min(outs[0], math.ceil(default_visible))
            outs[2] = max(outs[2], math.ceil(default_visible+max(cfg['reasoningTokens']*2, 1024)))
    elif combined:
        outs = [math.ceil(maximum*quantile(combined, p)) for p in (.1, .5, .9)]
        if len(samples)<5:
            outs[0] = min(outs[0], math.ceil(default_visible))
            outs[2] = max(outs[2], math.ceil(default_visible+max(cfg['reasoningTokens']*2, 1024)))
    else:
        outs = [math.ceil(default_visible*.8), math.ceil(default_visible+cfg['reasoningTokens']),
                math.ceil(default_visible*1.3+max(cfg['reasoningTokens']*2, 1024, basis['slots']*128))]
    outs[0], outs[2] = min(outs), max(outs)
    if len(samples)>=5:
        # Recent spread determines the envelope; modest tail room also covers
        # the fact that an observed quantile is not a future billing limit.
        outs[2] = max(outs[2], math.ceil(outs[1]+(outs[2]-outs[0])*.25))
    cache = [r['usage'] for r in samples if r['usage'].get('cacheRead') is not None and r['usage'].get('input')]
    coverage = len(cache)/len(samples) if samples else 0
    read, write = cfg['cacheReadRatio'], cfg['cacheWriteRatio']
    optimistic_read = read
    if cfg['cacheMode'] == 'none':
        read = write = optimistic_read = 0
    elif cfg['cacheMode'] == 'history':
        # Unknown cache fields are not labelled misses. Coverage discounts the
        # benefit used for prediction, avoiding selection bias from a few hits.
        observed = sum(r['cacheRead'] for r in cache)/sum(r['input'] for r in cache) if cache else 0
        optimistic_read = observed if len(cache)>=3 else observed*len(cache)/3
        read = optimistic_read*coverage
        writes = [r for r in cache if r.get('cacheWrite') is not None]
        write = (sum(r['cacheWrite'] for r in writes)/sum(r['input'] for r in writes)*len(writes)/max(1,len(samples))) if writes else 0
    read = min(read, 1-write)
    optimistic_read = min(optimistic_read, 1-write)
    tokens = [{'input': i, 'output': o, 'cacheRead': int(i*r), 'cacheWrite': int(i*write)}
              for i, o, r in zip(ins, outs, (optimistic_read, read, 0))]
    bills = [charge(t, cfg) for t in tokens]
    amounts = [b['total'] for b in bills]
    # Custom cache prices may exceed ordinary input prices; sort costs rather
    # than assuming the largest cache ratio always produces the lower bill.
    interval = {'low': min(amounts), 'high': max(amounts)} if all(x is not None for x in amounts) else {'low': None, 'high': None}
    return {**basis, 'tokens': tokens[1], 'lowerTokens': tokens[0], 'conservativeTokens': tokens[2],
            'cost': bills[1], 'conservativeCost': {'total': interval['high']}, 'range': interval,
            'sampleCount': len(samples), 'cacheSamples': len(cache), 'cacheCoverage': coverage,
            'cacheReadRatio': read, 'cacheWriteRatio': write,
            'reasoningSamples': len(reasoning), 'calibrationStable': coherent}


def estimate_bases(bases, cfg, model, history=()):
    results = [_prediction(b, cfg, history) for b in bases]
    def total(path):
        values = [r[path[0]][path[1]] for r in results]
        return float(sum((Decimal(str(v)) for v in values), Decimal(0))) if all(v is not None for v in values) else None
    def tokens(key):return {k: sum(r[key][k] for r in results) for k in RATE_KEYS}
    weight = max(1, sum(r['tokens']['input'] for r in results))
    return {'batches': results, 'requests': len(results), 'slots': sum(r['slots'] for r in results),
            'tokens': tokens('tokens'), 'lowerTokens': tokens('lowerTokens'), 'conservativeTokens': tokens('conservativeTokens'),
            'cost': total(('cost','total')), 'conservativeCost': total(('range','high')),
            'range': {'low': total(('range','low')), 'high': total(('range','high'))},
            'currency': cfg['currency'], 'historySamples': max((r['sampleCount'] for r in results), default=0),
            'cacheSamples': max((r['cacheSamples'] for r in results), default=0),
            'cacheCoverage': sum(r['cacheCoverage']*r['tokens']['input'] for r in results)/weight,
            'cacheReadRatio': sum(r['tokens']['cacheRead'] for r in results)/weight,
            'cacheWriteRatio': sum(r['tokens']['cacheWrite'] for r in results)/weight,
            'notes': ['区间按近期相似请求的输入、正文、推理和缓存分别估计；样本不足时扩大范围。',
                      '缓存字段缺失代表未知，缓存收益按样本覆盖率折减；推理属于输出，不重复相加。',
                      '区间用于规划，不是扣费上限；实际金额以服务商账单为准。']}


def estimate_batches(batches, cfg, model, history=()):
    return estimate_bases([estimate_basis(b, model, cfg) for b in batches], cfg, model, history)
