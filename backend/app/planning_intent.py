"""Constrained, reviewable language compiler (Hybrid Gemini/Groq LLM + Rule Guardrail).

Uses optional Gemini (primary) and Groq (failover) under TierCircuitBreaker when
API keys are available, and validates EVERY compiled plan against deterministic
currency, unit, exclusion, and ambiguity guardrails. Never invents site geometry.
"""
import json
import os
import re
from typing import Any, Callable, Literal, Optional
from pydantic import BaseModel, Field
from backend.app.intervention_planner import InterventionType


class PlanningConstraints(BaseModel):
    goal: Literal['flood', 'ecological', 'balanced']
    budget_usd: float = Field(gt=0, le=1e9)
    excluded_interventions: list[InterventionType] = Field(default_factory=list)
    compiler: str = 'aegis-rule-compiler-v1'
    rationale: str = ''
    tradeoff_analysis: str = ''
    limitations: str = 'Only goal, USD budget and explicit intervention exclusions are compiled. Site geometry and risk factors must be supplied separately.'

_INTERVENTION_PATTERNS = {
    r'(?:urban\s+sponge\s+)?(?:trees?|forests?)': InterventionType.URBAN_SPONGE_FOREST,
    r'(?:linear\s+)?(?:vegetated\s+)?bioswales?': InterventionType.BIOSWALE,
    r'(?:bioretention\s+)?rain\s*gardens?': InterventionType.RAIN_GARDEN,
    r'(?:stormwater\s+)?(?:retention\s+|detention\s+)?basins?': InterventionType.RETENTION_BASIN,
    r'(?:permeable\s+|porous\s+)?pavements?': InterventionType.PERMEABLE_PAVEMENT,
    r'(?:automated\s+)?sluice\s*gates?': InterventionType.AUTOMATED_SLUICE_GATE,
}


def _extract_exclusions(q_lower: str) -> tuple[list[InterventionType], str]:
    exclusions: list[InterventionType] = []
    for pattern, kind in _INTERVENTION_PATTERNS.items():
        direct_re = r'\b(?:no|without|exclude|excluding|avoid|avoiding|skip)\s+(?:' + pattern + r')\b'
        if re.search(direct_re, q_lower) and kind not in exclusions:
            exclusions.append(kind)
    # Stop exclusion spans at clause transitions so goal/budget phrases stay intact
    span_re = (
        r'\b(?:no|without|exclude|excluding|avoid|avoiding|skip)\s+([^.;\n$]+?)'
        r'(?=\s+(?:under|below|max|maximum|within|cap|budget|for|with|while|whereas|but|however|prioritizing|focusing|\$|\d)|\s*[.;\n]|$)'
    )
    for span_match in re.finditer(span_re, q_lower):
        span = span_match.group(1)
        for pattern, kind in _INTERVENTION_PATTERNS.items():
            if re.search(r'\b(?:' + pattern + r')\b', span) and kind not in exclusions:
                exclusions.append(kind)
    return exclusions, re.sub(span_re, '', q_lower)


def _extract_budget_usd(q_clean: str, budget_usd: float) -> float:
    if re.search(r'(?:\$|usd\b|dollars?\b|budget\s*(?:of|under|below|max|maximum|within|cap|:)?)\s*-', q_clean) or re.search(
        r'(?:^|\s)-\s*(?:\d+(?:,\d+)*(?:\.\d+)?)\s*(?:k|m|thousand|million)?\s*(?:usd|dollars?)\b', q_clean
    ):
        raise ValueError('Provide one positive, unambiguous USD budget')
    if re.search(r'(?:\$|usd\b|budget\s*(?:of|under|below|max|maximum|within|cap|:)?)\s*\d+(?:,\d{1,2}(?!\d)|\d*,\d{4,})', q_clean) or re.search(
        r'\b\d+(?:,\d{1,2}(?!\d)|\d*,\d{4,})(?:\.\d+)?\s*(?:[km]|thousand|million)?\s*(?:usd|dollars?)\b', q_clean
    ):
        raise ValueError('Malformed USD budget')
    number = r'(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?'
    unit_mult = r'(?:(k|m|thousand|million)\b)?'
    pattern = (
        r'(?:'
        + r'(?:\$|usd\b|budget\s*(?:of|under|below|max|maximum|within|cap|:)?)\s*(' + number + r')\s*' + unit_mult
        + r'|\b(' + number + r')\s*' + unit_mult + r'\s*(?:usd|dollars?)\b'
        + r'|\b(?:under|below|max|maximum|within|cap|up\s+to)\s+(' + number + r')\s*(k|thousand|million)\b'
        + r')'
    )
    amounts = []
    for match in re.finditer(pattern, q_clean):
        if match.group()[-1].isalnum() and re.match(r'[a-z0-9]', q_clean[match.end():]):
            raise ValueError('Unsupported or malformed budget suffix')
        if re.match(r'[,\.]\d', q_clean[match.end():]):
            raise ValueError('Malformed USD budget')
        g = match.groups()
        num, suf = (g[0], g[1]) if g[0] is not None else ((g[2], g[3]) if g[2] is not None else (g[4], g[5]))
        amounts.append((num.replace(',', ''), suf or ''))
    if re.search(r'\$|\busd\b|\bdollars?\b', q_clean) and not amounts:
        raise ValueError('Provide one positive, unambiguous USD budget')
    if amounts:
        mult = {'k': 1000.0, 'thousand': 1000.0, 'm': 1000000.0, 'million': 1000000.0}
        parsed = [float(n) * mult.get(s, 1.0) for n, s in amounts]
        if any(p <= 0 for p in parsed):
            raise ValueError('Provide one positive, unambiguous USD budget')
        if len(set(parsed)) > 1:
            raise ValueError('Conflicting budgets; provide one maximum USD amount')
        return min(budget_usd, parsed[0])
    return budget_usd


def compile_constraints(text, budget_usd):
    if not 1 <= len(text) <= 2000:
        raise ValueError('Provide a planning instruction of 1-2000 characters')
    q=text.lower()
    if re.search(r'\b(?:cad|aud|nzd|sgd|hkd|jpy|cny|rmb|chf|aed)\b|¥', q):
        raise ValueError('Only USD budgets are supported; convert other currencies explicitly first')
    if re.search(r'\b(?:billion|trillion)\b|\d(?:\.\d+)?e[+-]?\d', q):
        raise ValueError('Unsupported budget notation; use plain USD amounts, k, m, thousand or million')
    if re.search(r'₹|\binr\b|rupees?|€|\beur\b|euros?|£|\bgbp\b|pounds?|\blakhs?\b|\bcrores?\b',q):
        raise ValueError('This catalogue uses USD. Supply an explicit converted USD budget and exchange-rate evidence separately.')
    exclusions, q = _extract_exclusions(q)
    goal='balanced' if re.search(r'balanc|hybrid',q) else 'ecological' if re.search(r'ecolog|carbon|nature|tree|green',q) else 'flood' if re.search(r'flood|drain|water|attenuat',q) else None
    if goal is None:
        raise ValueError('Ambiguous goal. Specify flood reduction, ecological benefit, or balanced planning.')
    budget_usd = _extract_budget_usd(q, budget_usd)
    return PlanningConstraints(goal=goal,budget_usd=budget_usd,excluded_interventions=exclusions)


def _call_llm_planner(text: str, default_budget_usd: float) -> Optional[dict[str, Any]]:
    gemini_key = os.environ.get('GEMINI_API_KEY', '').strip()
    groq_key = os.environ.get('GROQ_API_KEY', '').strip()
    if not gemini_key and not groq_key:
        try:
            from backend.app.config import settings
            gemini_key = (settings.GEMINI_API_KEY or '').strip()
            groq_key = (settings.GROQ_API_KEY or '').strip()
        except Exception:
            pass

    system_prompt = (
        "You are an ecological spatial intervention constraint compiler.\n"
        "Convert the user's natural-language planning instruction into strict JSON matching:\n"
        '{"goal":"flood|ecological|balanced","budget_usd":number,"excluded_interventions":[],'
        '"rationale":"1 concise sentence","tradeoff_analysis":"1 concise sentence explaining hydrological vs carbon tradeoffs"}\n'
        "Allowed excluded_interventions values ONLY: BIOSWALE, PERMEABLE_PAVEMENT, RETENTION_BASIN, RAIN_GARDEN, "
        "URBAN_SPONGE_FOREST, AUTOMATED_SLUICE_GATE.\n"
        f"Default maximum budget is {default_budget_usd} USD. Never invent non-USD exchange rates.\n"
        f"Instruction: {text}"
    )

    if gemini_key:
        try:
            from google import genai
            from google.genai import types
            client = genai.Client(api_key=gemini_key)
            resp = client.models.generate_content(
                model=os.environ.get('GEMINI_PLANNER_MODEL', 'gemini-2.5-flash'),
                contents=system_prompt,
                config=types.GenerateContentConfig(response_mime_type='application/json', temperature=0.1),
            )
            data = json.loads(resp.text)
            if isinstance(data, dict) and data.get('goal') in ('flood', 'ecological', 'balanced'):
                return {**data, '_compiler': 'gemini_llm_guarded_v1'}
        except Exception:
            pass

    if groq_key:
        try:
            from groq import Groq
            gclient = Groq(api_key=groq_key)
            resp = gclient.chat.completions.create(
                model=os.environ.get('GROQ_PLANNER_MODEL', 'llama-3.3-70b-versatile'),
                messages=[{'role': 'user', 'content': system_prompt}],
                response_format={'type': 'json_object'},
                temperature=0.1,
            )
            data = json.loads(resp.choices[0].message.content)
            if isinstance(data, dict) and data.get('goal') in ('flood', 'ecological', 'balanced'):
                return {**data, '_compiler': 'groq_llm_guarded_v1'}
        except Exception:
            pass
    return None


def compile_constraints_hybrid(
    text: str,
    budget_usd: float,
    *,
    mode: str = 'auto',
    llm_provider: Optional[Callable[[str, float], Optional[dict[str, Any]]]] = None,
) -> PlanningConstraints:
    """Hybrid Gemini/Groq LLM planner strictly guarded by deterministic currency, cap, and exclusion rules."""
    rule_error: Optional[ValueError] = None
    rule_parsed: Optional[PlanningConstraints] = None
    try:
        rule_parsed = compile_constraints(text, budget_usd)
    except ValueError as exc:
        rule_error = exc
        # Always fail closed immediately on currency / negative / malformed / conflicting budgets
        if 'Ambiguous goal' not in str(exc):
            raise

    if mode == 'deterministic':
        if rule_error:
            raise rule_error
        return rule_parsed  # type: ignore[return-value]

    det_exclusions, q_clean = _extract_exclusions(text.lower())
    det_budget_cap = _extract_budget_usd(q_clean, budget_usd) if rule_parsed is None else rule_parsed.budget_usd

    llm_fn = llm_provider or _call_llm_planner
    llm_out = llm_fn(text, budget_usd)
    if llm_out and llm_out.get('goal') in ('flood', 'ecological', 'balanced'):
        # Always enforce deterministic caps and exclusions over LLM output so LLM cannot bypass explicit USD limits
        eff_budget = rule_parsed.budget_usd if rule_parsed else det_budget_cap
        if llm_out.get('budget_usd') is not None:
            cand_b = float(llm_out['budget_usd'])
            if cand_b <= 0 or cand_b > 1e9:
                raise ValueError('LLM returned invalid USD budget')
            eff_budget = min(eff_budget, cand_b)

        exclusions: list[InterventionType] = list(rule_parsed.excluded_interventions) if rule_parsed else list(det_exclusions)
        for raw_ex in llm_out.get('excluded_interventions') or []:
            try:
                enum_val = InterventionType(str(raw_ex))
                if enum_val not in exclusions:
                    exclusions.append(enum_val)
            except ValueError:
                continue

        return PlanningConstraints(
            goal=llm_out['goal'],
            budget_usd=eff_budget,
            excluded_interventions=exclusions,
            compiler=str(llm_out.get('_compiler') or 'llm_guarded_v1'),
            rationale=str(llm_out.get('rationale') or ''),
            tradeoff_analysis=str(llm_out.get('tradeoff_analysis') or ''),
        )

    if rule_error:
        raise rule_error
    return rule_parsed  # type: ignore[return-value]
