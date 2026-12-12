"""Grounded rules and optional structured model inference."""
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from .io import (SENTIMENTS, SUPPORT, USAGES, ContractError, key, now, read_json,
                 require, write_json)

PROMPT = Path(__file__).with_name("prompt.txt").read_text(encoding="utf-8")
RULE_VERSION = "rules-1"
FLOW_VERSION = "evidence-flow-4"


class ModelFailure(ContractError):
    """A bounded inference failure, distinct from semantic lack of context."""


def locate_quotes(result, ctx):
    """Derive positions from literal, unique matches; never trust model offsets."""
    require(isinstance(result, dict), "Model response must be an object")
    rows = result.get("quotes")
    require(isinstance(rows, list) and rows, "At least one source quote is required")
    located = []
    for row in rows:
        quote = row.get("quote") if isinstance(row, dict) else None
        require(isinstance(quote, str) and quote.strip(), "Invalid source quote")
        start = ctx["quote"].find(quote)
        if start < 0:
            raise ModelFailure("quote_not_found")
        if ctx["quote"].find(quote, start + 1) >= 0:
            raise ModelFailure("quote_ambiguous")
        located.append({"quote": quote, "start": start})
    return {**result, "quotes": located}


def grouped(ctx):
    if ctx.get("citation_group", {}).get("is_group"):
        return True
    if any(warning.casefold().startswith("grouped citation:")
           for warning in ctx.get("extraction_warnings", [])):
        return True
    marker = ctx["callout"]["marker"]
    if not marker:
        return False
    if re.search(r"\[\s*\d+\s*[-–,;]\s*\d+|\([^()]*\b(?:19|20)\d{2}[a-z]?\s*;[^()]*\b(?:19|20)\d{2}", marker):
        return True
    quote = ctx["quote"]
    for cluster in re.findall(r"\[[^\[\]]+\]|\([^()]+\)", quote):
        if marker.strip("()[]") not in cluster:
            continue
        if re.search(r"\[\s*\d+\s*[-–,;]\s*\d+|\b(?:19|20)\d{2}[a-z]?\s*;[^()]*\b(?:19|20)\d{2}",
                     cluster):
            return True
    return False


def attribution_policy(result, ctx, target_work=None):
    """Keep claims only at the attribution level the model can substantiate."""
    attribution = result.get("attribution", {})
    uncertain = attribution.get("uncertainties", [])
    specific = bool(set(result.get("usage_labels", [])) & {
        "method_adoption", "method_extension", "resource_reuse"})
    shared = (attribution.get("scope") == "shared_group"
              and result.get("usage_labels") == ["background"]
              and result.get("sentiment") == "neutral")
    target = attribution.get("scope") == "target" and bool(attribution.get("target_anchor"))
    needs_named_anchor = ("method_extension" in result.get("usage_labels", [])
                          or (grouped(ctx) and not shared)
                          or result.get("sentiment") in {"positive", "negative", "mixed"})
    anchor = attribution.get("target_anchor", "").casefold()
    identities = []
    if target_work:
        title = target_work["title"]
        identities.append(title.casefold())
        short = title.split(":")[0]
        if re.fullmatch(r"[A-Z][A-Z0-9-]{2,24}", short):
            identities.append(short.casefold())
        identities.extend(a["name"].split()[-1].casefold() for a in target_work.get("authors", [])
                          if a.get("name") and len(a["name"].split()[-1]) >= 3)
    named_identity = target and any(re.search(r"(?<!\w)" + re.escape(x) + r"(?!\w)", anchor)
                                   for x in identities)
    unsafe = (result.get("support_status") == "supported" and (
        (attribution.get("scope") == "uncertain") or
        (attribution.get("scope") == "shared_group" and not shared) or
        (grouped(ctx) and not (shared or target)) or
        (needs_named_anchor and not named_identity) or
        (specific and ("target_identity" in uncertain or "target_contribution" in uncertain)) or
        (result.get("sentiment") in {"positive", "negative", "mixed"} and "sentiment" in uncertain)))
    if unsafe:
        return {**result, "support_status": "insufficient", "usage_labels": [],
                "sentiment": "unknown", "needs_context": True,
                "rationale": "归属检查降级：" + result["rationale"],
                "policy_downgrade": "unresolved_attribution"}
    return result


def insufficient(ctx, title, reason, needs_context=True):
    return {
        "target_contribution": title, "usage_labels": [], "sentiment": "unknown",
        "support_status": "insufficient", "rationale": reason,
        "limitations": "现有片段不足以确定该目标贡献的用途或评价。",
        "quotes": [{"quote": ctx["quote"], "start": 0}], "needs_context": needs_context,
    }


def rules(ctx, target):
    title = target["title"]
    marker = ctx["callout"]["marker"]
    if ctx["citation_link_status"] != "verified" or grouped(ctx):
        return insufficient(ctx, title, "正文归属不清，或目标属于并列引文。")

    text = ctx["quote"]
    table_judgment = comparison_table(ctx, title)
    if table_judgment:
        return table_judgment
    # Split at sentence endings outside the target marker and common abbreviations.
    masked = text.replace(marker, "\x00" * len(marker))
    endings = [m.end() for m in re.finditer(r"[!?。！？]|(?<!\bet al)(?<!\be\.g)(?<!\bi\.e)\.(?=\s|$)", masked)]
    starts = [0, *endings]
    for start, end in zip(starts, [*endings, len(text)]):
        statement = text[start:end].strip()
        if marker not in statement:
            continue
        judgment = rule_statement(statement, marker, title)
        if judgment:
            judgment["quotes"] = [{"quote": statement, "start": text.index(statement, start)}]
            return judgment
    return insufficient(ctx, title, "规则未能确定目标所指或正文用途。")


def comparison_table(ctx, title):
    text, marker = ctx["quote"], ctx["callout"]["marker"]
    lines = text.splitlines()
    if ctx["context_scope"] == "sentence" or not lines:
        return None
    caption = lines[0].strip()
    if not re.match(r"Table\s+\d+[:.]\s+.*\bresults?\b", caption, re.I):
        return None
    rows = [line.strip() for line in lines[1:]
            if re.search(r"(?:\s+\d+\.\d+){2}", line)]
    matching = [line for line in rows if marker in line]
    if len(rows) < 2 or len(matching) != 1:
        return None
    return {
        "target_contribution": matching[0].split(marker, 1)[0].strip() or title,
        "usage_labels": ["result_comparison"], "sentiment": "neutral", "support_status": "supported",
        "rationale": "目标列在包含多个模型的结果对照表内，表题说明了比较场景。",
        "limitations": "仅表示论文报告了该组合的比较结果。数值没有归因到目标方法，也不证明作者表态。",
        "quotes": [{"quote": line, "start": text.index(line)} for line in (caption, matching[0])],
        "needs_context": False,
    }


def rule_statement(statement, marker, title):
    before, after = statement.split(marker, 1)
    if re.search(r"\[[0-9]|\b(?:19|20)\d{2}[a-z]?\)", before + after):
        return None
    subject = before.strip().casefold()
    tail = after.strip().casefold()
    labels = []
    contribution = title
    sentiment = "neutral"
    limit = "结论限于本片段和所述实验条件。"
    reason = "正文给出了与目标引用直接关联的用途。"

    if not re.search(r"\b(?:do not|did not|does not|not use|not adopt|without|would|could|might|may|if|plan to)\b",
                     subject):
        match = re.search(
            r"\bwe\s+(?P<verb>adopt(?:ed)?|use(?:d)?|reus(?:e|ed)|extend(?:ed)?|adapt(?:ed)?|implement(?:ed)?)"
            r"\s+(?P<object>[^;:.]{2,100})\s*$", subject
        )
        if match:
            verb, obj = match["verb"], match["object"].strip()
            if re.search(r"\b(?:dataset|corpus|benchmark dataset|source code|annotations?|data)\b", obj):
                labels.append("resource_reuse")
            elif not re.search(r"\b(?:baseline|comparison|idea|inspir\w*|results?|our|own|compared|unlike)\b", obj) and re.search(
                r"\b(?:method|model|algorithm|encoder|decoder|architecture|module|approach|mechanism)\b", obj
            ):
                if verb.startswith(("extend", "adapt")):
                    if re.search(r"\b(?:by|with|to)\s+\w+", tail):
                        labels.append("method_extension")
                else:
                    labels.append("method_adoption")
            if labels:
                contribution = match["object"].strip().capitalize()

    if (re.search(r"\b(?:as a baseline|as baselines|we compare)\b", subject + " " + tail)
            and not re.search(r"\b(?:not|without)\b", subject)):
        labels.append("result_comparison")
        if "method_adoption" in labels:
            labels.remove("method_adoption")
    if re.search(r"\b(?:related work|prior work|previous studies)\b", subject) and not labels:
        labels.append("background")
    positive = r"\b(?:is|are|was|proved|remains)\s+(?:particularly |consistently |both )?(?:effective|efficient|accurate|robust|reliable|useful)(?=\b)"
    negative = r"\b(?:fails? to|struggles? (?:with|on|to)|(?:is|are|was) (?:ineffective|unreliable|inaccurate)|performs? poorly)\b"
    rejected = re.search(r"\b(?:not|no|might|could|may|our|ours|if|would|whether)\b", tail)
    target_is_subject = not subject or bool(re.match(
        r"^(?:(?:the|the cited)\s+)?(?:[\w-]+\s+){0,4}(?:method|model|approach|algorithm|encoder|dataset)$",
        subject))
    if target_is_subject and not rejected and (re.match(positive[2:], tail) or re.match(negative[2:], tail)):
        pos, neg = bool(re.search(positive, tail)), bool(re.search(negative, tail))
        sentiment = "mixed" if pos and neg else "positive" if pos else "negative"
        reason = "正文明确评价了该目标贡献，适用场景与转折以短引为准。"
        if not labels:
            labels.append("other")
    if not labels:
        return None
    return {"target_contribution": contribution, "usage_labels": labels, "sentiment": sentiment,
            "support_status": "supported", "rationale": reason, "limitations": limit,
            "needs_context": False}


def validate_judgment(result, ctx, target=None):
    require(isinstance(result, dict), "Model response must be an object")
    for field in ("target_contribution", "rationale", "limitations"):
        require(isinstance(result.get(field), str) and result[field].strip(), f"Invalid {field}")
    labels = result.get("usage_labels")
    require(isinstance(labels, list) and all(isinstance(x, str) and x in USAGES for x in labels)
            and len(set(labels)) == len(labels), "Invalid usage_labels")
    require(result.get("sentiment") in SENTIMENTS and result.get("support_status") in SUPPORT
            and type(result.get("needs_context")) is bool, "Invalid sentiment/support/context flag")
    quotes = result.get("quotes")
    if "attribution" in result:
        attribution = result["attribution"]
        require(isinstance(attribution, dict) and attribution.get("scope") in {"target", "shared_group", "uncertain"}
                and isinstance(attribution.get("target_anchor"), str)
                and isinstance(attribution.get("uncertainties"), list)
                and all(x in {"target_identity", "target_contribution", "sentiment", "context_missing"}
                        for x in attribution["uncertainties"]), "Invalid attribution")
    require(isinstance(quotes, list) and quotes, "At least one source quote is required")
    for row in quotes:
        quote, start = row.get("quote"), row.get("start")
        require(isinstance(quote, str) and quote.strip() and type(start) is int and start >= 0
                and ctx["quote"][start:start + len(quote)] == quote, "Source quote/offset mismatch")
    if result["support_status"] == "supported":
        attribution = result.get("attribution", {})
        shared = (attribution.get("scope") == "shared_group" and labels == ["background"]
                  and result["sentiment"] == "neutral")
        named = attribution.get("scope") == "target" and bool(attribution.get("target_anchor"))
        require(labels and ctx["citation_link_status"] == "verified" and (not grouped(ctx) or shared or named)
                and any(ctx["callout"]["marker"] in row["quote"] for row in quotes),
                "A supported claim needs a verified, individually attributable citation with callout")
        if named:
            require(any(attribution["target_anchor"] in row["quote"] for row in quotes),
                    "Attribution anchor absent from source quotes")
        require(not (set(labels) & {"method_adoption", "method_extension", "resource_reuse"}
                     and set(attribution.get("uncertainties", [])) & {"target_identity", "target_contribution"}),
                "A specific claim contradicts unresolved target attribution")
    if target is not None:
        require(result.get("target_work_id") == target["work_id"], "Wrong target work in model judgment")
        if result["support_status"] == "supported":
            contribution = " ".join(result["target_contribution"].casefold().split())
            sources = [target["title"], *(row["quote"] for row in quotes)]
            require(any(contribution in " ".join(text.casefold().split()) for text in sources),
                    "The model named a contribution absent from the citations and target title")
    return result


class Judge:
    def __init__(self, root, settings, config_path, offline):
        self.root = root
        self.settings = settings
        self.backend = settings.get("backend", "rules")
        require(self.backend in {"rules", "chat_completions", "hybrid", "replay"}, "Unknown model backend")
        self.offline = offline
        self.name = settings.get("model") or os.getenv(settings.get("model_env", "C_MODEL_NAME"))
        self.endpoint = os.getenv(settings.get("endpoint_env", "C_MODEL_ENDPOINT"))
        self.secret = os.getenv(settings.get("key_env", "C_MODEL_API_KEY"))
        directory = settings.get("replay_dir")
        self.replay = (config_path.parent / directory).resolve() if directory else None
        self.max_attempts = settings.get("max_attempts", 2)
        self.timeout = settings.get("timeout_seconds", 25)
        self.max_tokens = settings.get("max_tokens", 700)
        require(type(self.max_attempts) is int and 1 <= self.max_attempts <= 3
                and 0 < self.timeout <= 120 and type(self.max_tokens) is int and self.max_tokens > 0,
                "Invalid model bounds")
        self.thinking = settings.get("thinking")
        self.reasoning_effort = settings.get("reasoning_effort")
        require(self.thinking is None or self.thinking in ({"type": "enabled"}, {"type": "disabled"}),
                "Invalid thinking setting")
        require(self.reasoning_effort is None or self.reasoning_effort in {"none", "low", "high", "max"},
                "Invalid reasoning_effort")

    def _record(self, trace_id, entry):
        # User-provided provider keys must never be archived, including in an error response.
        if self.secret:
            serialized = json.dumps(entry, ensure_ascii=False)
            if self.secret in serialized:
                entry = json.loads(serialized.replace(self.secret, "[REDACTED]"))
        write_json(self.root / "raw/model_outputs" / (trace_id + ".json"), entry)

    def classify(self, ctx, target):
        if self.backend == "rules" or ctx["citation_link_status"] != "verified":
            return validate_judgment(rules(ctx, target), ctx), [], None
        if self.backend == "hybrid":
            deterministic = validate_judgment(rules(ctx, target), ctx)
            if deterministic["support_status"] == "supported":
                return deterministic, [], None
        inputs = {"context": {field: ctx[field] for field in
                             ("context_id", "quote", "context_scope", "callout", "bibliography_entry",
                              "extraction_warnings", "location")},
                  "target": {field: target.get(field) for field in
                             ("work_id", "title", "year", "external_ids", "authors")}}
        inputs["context"]["citation_group"] = ctx.get("citation_group")
        inputs["context"]["link_diagnostics"] = ctx.get("link_diagnostics", [])
        request = {"model": self.name, "messages": [{"role": "system", "content": PROMPT},
                   {"role": "user", "content": json.dumps(inputs, ensure_ascii=False, sort_keys=True)}],
                   "temperature": 0, "max_tokens": self.max_tokens,
                   "response_format": {"type": "json_object"}}
        if self.thinking is not None:
            request["thinking"] = self.thinking
        if self.reasoning_effort is not None:
            request["reasoning_effort"] = self.reasoning_effort
        trace_ids = []
        stage_attempt = 0
        reviewing = False
        mode = "replay" if self.offline or self.backend == "replay" else "online"
        for attempt in range(1, self.max_attempts * 2 + 1):
            stage_attempt += 1
            input_sha = key(request)
            trace_id = "MODEL_" + key([input_sha, mode, now(), attempt])[:24]
            entry = {"mode": mode, "attempt": attempt, "created_at": now(),
                     "input_sha256": input_sha, "prompt_sha256": key(PROMPT), "request": request,
                     "flow_version": FLOW_VERSION}
            try:
                response = self.response(mode, request, input_sha, attempt)
                entry["response"] = response
                choice = response["choices"][0]
                if choice.get("finish_reason") == "length":
                    raise ModelFailure("output_truncated")
                parsed = json.loads(choice["message"]["content"])
                parsed = locate_quotes(parsed, ctx)
                entry["located_judgment"] = parsed
                parsed = attribution_policy(parsed, ctx, target)
                validate_judgment(parsed, ctx, target)
                entry["normalized_judgment"] = parsed
                entry["quote_location_method"] = "unique_exact_match"
                risky = (parsed["support_status"] == "supported" and (
                    "method_extension" in parsed["usage_labels"] or grouped(ctx) or
                    parsed["sentiment"] in {"positive", "negative", "mixed"}))
                entry["stage"] = "review" if reviewing else "classify"
                entry["status"] = "review_requested" if risky and not reviewing else "succeeded"
            except ModelFailure as err:
                entry["status"] = str(err)
            except json.JSONDecodeError:
                entry["status"] = "invalid_json"
            except HTTPError as err:
                entry["status"] = f"http_{err.code}"
                entry["response"] = err.read(1_000_000).decode("utf-8", errors="replace")
            except (URLError, TimeoutError):
                entry["status"] = "network_error"
            except FileNotFoundError:
                entry["status"] = "cache_miss"
            except (KeyError, IndexError, AttributeError, TypeError, ValueError) as err:
                entry["status"] = "model_config_missing" if str(err) == "model_config_missing" else "invalid_response"
                entry["error_type"] = type(err).__name__
            self._record(trace_id, entry)
            trace_ids.append(trace_id)
            if entry["status"] == "succeeded":
                return parsed, trace_ids, None
            if entry["status"] == "review_requested":
                reviewing, stage_attempt = True, 0
                request = {**request, "messages": [*request["messages"],
                    {"role": "assistant", "content": choice["message"]["content"]},
                    {"role": "user", "content": "请独立复核刚才的草稿，返回同一JSON结构的最终判断。重点核对：这是目标论文的具体贡献还是泛指同类技术？limitations是否否定了支持结论？组引用能否单独归属？评价是否针对目标？若无法确认目标身份或具体贡献，填写对应uncertainties并降级insufficient；共同背景仅能shared_group、background、neutral。保留完整原文短引，不需要增加肯定结论。"}]}
                continue
            if stage_attempt >= self.max_attempts:
                break
            if entry["status"] in {"cache_miss", "model_config_missing", "output_truncated"} or (
                    entry["status"].startswith("http_4") and entry["status"] not in {"http_408", "http_429"}):
                break
            feedback = {
                "quote_not_found": "短引没有在context.quote中逐字出现。请重新逐字复制，不改空格和标点。",
                "quote_ambiguous": "短引在context.quote中出现多次。请复制更长的相邻原文以唯一定位，不要提供位置数字。",
                "invalid_json": "响应不是有效JSON。请返回一个完整的JSON对象。",
                "invalid_response": '响应未通过字段、目标或证据校验。quotes必须是[{"quote":"原文"}]对象数组。请检查目标ID、标签和逐字短引，无法支持时保留insufficient。',
            }.get(entry["status"])
            if feedback:
                # Retry the same semantic task with a bounded, program-generated correction.
                request = {**request, "messages": [*request["messages"],
                           {"role": "user", "content": feedback}]}
        return insufficient(ctx, target["title"], "模型判断不可用，原始调用记录已保存。",
                            needs_context=False), trace_ids, entry["status"]

    def response(self, mode, request, input_sha, attempt):
        if mode == "replay":
            if not self.replay or not self.replay.is_dir():
                raise FileNotFoundError
            suffix = f".{attempt}.json"
            path = self.replay / (input_sha + suffix)
            if path.is_file():
                return read_json(path)
            for response_path in sorted(self.replay.glob("MODEL_*.json")):
                saved = read_json(response_path)
                if (saved.get("input_sha256") == input_sha and saved.get("attempt") == attempt
                        and saved.get("mode") == "online" and "response" in saved):
                    return saved["response"]
            raise FileNotFoundError
        if not (self.endpoint and urlsplit(self.endpoint).scheme == "https" and self.name and self.secret):
            raise ContractError("model_config_missing")
        http = Request(self.endpoint, data=json.dumps(request).encode(),
                       headers={"Authorization": "Bearer " + self.secret,
                                "Content-Type": "application/json"}, method="POST")
        with urlopen(http, timeout=self.timeout) as stream:
            raw = stream.read(4_000_001).decode("utf-8", errors="replace")
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw
